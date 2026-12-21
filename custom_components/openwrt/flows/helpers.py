"""Helper functions and Markdown generators for OpenWrt config/options flows."""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.helpers import device_registry as dr

from ..const import (
    CONF_CONSIDER_HOME,
    CONF_MANUAL_TRACKED_DEVICES,
    CONF_MQTT_BROKER,
    CONF_MQTT_MANAGED,
    CONF_MQTT_PASSWORD,
    CONF_MQTT_PORT,
    CONF_MQTT_PRESENCE,
    CONF_MQTT_USERNAME,
    CONF_MQTT_ZONE,
    CONF_REDEPLOY_MQTT,
    CONF_TRACKED_DEVICES,
)
from ..helpers.mqtt_broker import (
    BrokerDefaults,
    generate_broker_password,
    generate_broker_username,
)
from .reports import _generate_diagnostic_report as _generate_diagnostic_report
from .reports import _generate_package_table as _generate_package_table
from .reports import _generate_permission_table as _generate_permission_table

_LOGGER = logging.getLogger(__name__)


# Shown in place of a stored manual broker password, so the form never sends
# it to the browser. Submitting it back keeps the stored password.
PASSWORD_UNCHANGED = "__**password_not_changed**__"


def mqtt_presence_schema(
    current: Mapping[str, Any], defaults: BrokerDefaults | None, enabled: bool
) -> vol.Schema:
    """Build the MQTT presence form, pre-filled from the entry or HA's broker.

    A managed login shows as empty username and password: leaving them empty
    keeps it managed, typing a login switches to that login. The login fields
    use suggested values, not defaults: the frontend leaves a cleared optional
    field out, and a default would put the old value back.
    """
    manual = not current.get(CONF_MQTT_MANAGED, False)
    username = current.get(CONF_MQTT_USERNAME) if manual else None
    password = (
        PASSWORD_UNCHANGED if manual and current.get(CONF_MQTT_PASSWORD) else None
    )
    return vol.Schema(
        {
            vol.Required(CONF_MQTT_PRESENCE, default=enabled): bool,
            vol.Optional(
                CONF_MQTT_BROKER,
                default=current.get(CONF_MQTT_BROKER)
                or (defaults.broker if defaults else ""),
            ): str,
            vol.Optional(
                CONF_MQTT_PORT,
                default=current.get(CONF_MQTT_PORT)
                or (defaults.port if defaults else 1883),
            ): int,
            vol.Optional(
                CONF_MQTT_USERNAME, description={"suggested_value": username}
            ): str,
            vol.Optional(
                CONF_MQTT_PASSWORD, description={"suggested_value": password}
            ): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
            ),
        }
    )


def mqtt_presence_options(
    user_input: Mapping[str, Any],
    current: Mapping[str, Any],
    defaults: BrokerDefaults | None,
    router_name: str,
    rotate: bool = False,
) -> dict[str, Any]:
    """Turn the submitted MQTT presence form into options.

    A cleared field means an empty value, and ``PASSWORD_UNCHANGED`` means the
    stored password (unlike core MQTT, where a cleared password also keeps it:
    here an empty login must mean a managed or anonymous one). An empty username means "Home Assistant manages the
    login" when the broker allows it: the current managed login is kept (with
    a new password if ``rotate``), otherwise a new one is generated. The user
    itself is created when the scripts are deployed.
    """
    password = user_input.get(CONF_MQTT_PASSWORD, "")
    if password == PASSWORD_UNCHANGED:
        # MQTT has no password without a username.
        password = (
            current.get(CONF_MQTT_PASSWORD, "")
            if user_input.get(CONF_MQTT_USERNAME)
            else ""
        )
    options = {
        **user_input,
        CONF_MQTT_USERNAME: user_input.get(CONF_MQTT_USERNAME, ""),
        CONF_MQTT_PASSWORD: password,
        CONF_MQTT_MANAGED: False,
    }
    if options[CONF_MQTT_USERNAME] or not (defaults and defaults.managed):
        return options
    options[CONF_MQTT_MANAGED] = True
    if current.get(CONF_MQTT_MANAGED) and current.get(CONF_MQTT_USERNAME):
        options[CONF_MQTT_USERNAME] = current[CONF_MQTT_USERNAME]
        options[CONF_MQTT_PASSWORD] = (
            generate_broker_password() if rotate else current[CONF_MQTT_PASSWORD]
        )
    else:
        options[CONF_MQTT_USERNAME] = generate_broker_username(router_name)
        options[CONF_MQTT_PASSWORD] = generate_broker_password()
    return options


# Options the MQTT presence form sets, besides the toggle.
MQTT_LOGIN_KEYS = (
    CONF_MQTT_BROKER,
    CONF_MQTT_PORT,
    CONF_MQTT_USERNAME,
    CONF_MQTT_PASSWORD,
    CONF_MQTT_MANAGED,
)


# Configuration options that require redeploying MQTT presence scripts to the router when changed
MQTT_PRESENCE_REDEPLOY_KEYS = {
    CONF_MQTT_BROKER,
    CONF_MQTT_PORT,
    CONF_MQTT_USERNAME,
    CONF_MQTT_PASSWORD,
    CONF_MQTT_ZONE,
    CONF_CONSIDER_HOME,
    CONF_TRACKED_DEVICES,
    CONF_MANUAL_TRACKED_DEVICES,
}


def should_redeploy_mqtt_presence(
    current_options: Mapping[str, Any],
    new_options: Mapping[str, Any],
) -> bool:
    """Check if MQTT presence configuration or any associated parameter has changed."""
    # 1. Newly enabled
    if new_options.get(CONF_MQTT_PRESENCE) and not current_options.get(
        CONF_MQTT_PRESENCE
    ):
        return True

    # 2. Currently enabled: check explicitly requested redeploy or parameter changes
    if new_options.get(CONF_MQTT_PRESENCE):
        if new_options.get(CONF_REDEPLOY_MQTT):
            return True
        for key in MQTT_PRESENCE_REDEPLOY_KEYS:
            if key in new_options and new_options[key] != current_options.get(key):
                return True

    return False


def should_remove_mqtt_presence(
    current_options: Mapping[str, Any],
    new_options: Mapping[str, Any],
) -> bool:
    """Check if MQTT presence was previously enabled but is now disabled."""
    return bool(
        current_options.get(CONF_MQTT_PRESENCE, False)
        and not new_options.get(CONF_MQTT_PRESENCE, False)
    )


def should_remove_broker_user(
    current_options: Mapping[str, Any],
    new_options: Mapping[str, Any],
) -> bool:
    """Check if the managed login the router used is no longer used."""
    return bool(
        current_options.get(CONF_MQTT_MANAGED)
        and current_options.get(CONF_MQTT_USERNAME)
        and not (
            new_options.get(CONF_MQTT_PRESENCE)
            and new_options.get(CONF_MQTT_MANAGED)
            and new_options.get(CONF_MQTT_USERNAME)
            == current_options[CONF_MQTT_USERNAME]
        )
    )


def _build_mqtt_deploy_args(
    data: Mapping[str, Any],
) -> tuple[dict[str, Any], list[str], Any]:
    """Build MQTT presence deployment parameters from configuration data."""
    mqtt_config = {
        "broker": data.get(CONF_MQTT_BROKER, ""),
        "port": data.get(CONF_MQTT_PORT, 1883),
        "username": data.get(CONF_MQTT_USERNAME, ""),
        "password": data.get(CONF_MQTT_PASSWORD, ""),
        "zone": data.get(CONF_MQTT_ZONE, "zone.home"),
    }

    tracked_devices: list[str] = list(data.get(CONF_TRACKED_DEVICES, []))
    manual_devices = data.get(CONF_MANUAL_TRACKED_DEVICES, "")
    if isinstance(manual_devices, str) and manual_devices.strip():
        tracked_devices.extend(manual_devices.splitlines())

    consider_home = data.get(CONF_CONSIDER_HOME)
    return mqtt_config, tracked_devices, consider_home


def _resolve_tracked_device_label(
    mac: str,
    original_mac: str,
    hostname: str | None = None,
    shared_hostnames: dict[str, str] | None = None,
    hass: Any = None,
    suffix: str = "",
) -> str:
    """Resolve human-readable label for a tracked device across multiple registries."""
    from ..helpers.mac_vendor import get_mac_vendor_info

    local = ""
    if isinstance(hostname, str) and type(hostname).__name__ != "MagicMock":
        trimmed = hostname.strip()
        if trimmed and trimmed != "*":
            local = trimmed

    shared = ""
    if isinstance(shared_hostnames, dict):
        cand_shared = shared_hostnames.get(mac, "")
        if isinstance(cand_shared, str) and type(cand_shared).__name__ != "MagicMock":
            shared = cand_shared.strip()

    ha_name = ""
    if hass is not None:
        with contextlib.suppress(Exception):
            dev_reg = dr.async_get(hass)
            ha_dev = None
            if hasattr(dev_reg, "async_get_device_by_connection"):
                ha_dev = dev_reg.async_get_device_by_connection(
                    (dr.CONNECTION_NETWORK_MAC, mac), None
                )
            elif hasattr(dev_reg, "async_get_devices"):
                devs = dev_reg.async_get_devices(
                    connections={(dr.CONNECTION_NETWORK_MAC, mac)}
                )
                if devs:
                    ha_dev = devs[0]
            elif hasattr(dev_reg, "async_get_device"):
                ha_dev = dev_reg.async_get_device(
                    connections={(dr.CONNECTION_NETWORK_MAC, mac)}
                )
            if ha_dev:
                cand = getattr(ha_dev, "name_by_user", None) or getattr(
                    ha_dev, "name", None
                )
                if (
                    isinstance(cand, str)
                    and type(cand).__name__ != "MagicMock"
                    and cand.strip()
                    and cand.lower() != mac.lower()
                ):
                    ha_name = cand.strip()

    vendor_name = ""
    if not (local or shared or ha_name):
        if vendor_info := get_mac_vendor_info(mac):
            mfg, model = vendor_info
            vendor_name = f"{mfg} {model}".strip() if model else mfg

    name = local or shared or ha_name or vendor_name or original_mac
    return f"{name} ({original_mac}){suffix}"


class _SelectorProxy:
    def __getattr__(self, name: str) -> Any:
        from .. import config_flow

        sel = getattr(config_flow, "selector", None)
        if sel is not None and sel is not self:
            return getattr(sel, name)
        from homeassistant.helpers import selector as ha_selector

        return getattr(ha_selector, name)


class _TranslationProxy:
    def __getattr__(self, name: str) -> Any:
        from .. import config_flow

        trans = getattr(config_flow, "translation", None)
        if trans is not None and trans is not self:
            return getattr(trans, name)
        from homeassistant.helpers import translation as ha_trans

        return getattr(ha_trans, name)


selector = _SelectorProxy()
translation = _TranslationProxy()
