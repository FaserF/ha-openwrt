"""Tests for the broker login MQTT presence creates and manages itself."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import probatio
import pytest
from homeassistant.auth.providers import homeassistant as auth_ha
from homeassistant.helpers import config_validation as cv

from custom_components.openwrt.const import (
    CONF_MQTT_BROKER,
    CONF_MQTT_MANAGED,
    CONF_MQTT_PASSWORD,
    CONF_MQTT_PRESENCE,
    CONF_MQTT_USERNAME,
    DOMAIN,
)
from custom_components.openwrt.flows.helpers import (
    mqtt_presence_schema,
)
from custom_components.openwrt.helpers import mqtt_broker
from custom_components.openwrt.helpers.mqtt_broker import (
    BrokerDefaults,
)

MANAGED = BrokerDefaults(broker="192.0.2.10", port=1883, managed=True)
# Random per run: no password literal for secret scanners to flag.
USERNAME = "openwrt-r"
PASSWORD = mqtt_broker.generate_broker_password()
OLD_PASSWORD = mqtt_broker.generate_broker_password()
EXTERNAL = BrokerDefaults(broker="broker.example", port=1883, managed=False)

MANAGED_OPTIONS = {
    CONF_MQTT_PRESENCE: True,
    CONF_MQTT_MANAGED: True,
    CONF_MQTT_USERNAME: USERNAME,
    CONF_MQTT_PASSWORD: PASSWORD,
}


def _hass_with_mqtt(broker: str | None, hassio: bool = True) -> MagicMock:
    hass = MagicMock()
    hass.config.components = {"hassio", "mqtt"} if hassio else {"mqtt"}
    entries = [] if broker is None else [MagicMock(data={"broker": broker})]
    hass.config_entries.async_entries = MagicMock(return_value=entries)
    return hass


def _form(current: dict) -> dict:
    """Serialize the MQTT presence form the way the REST API does."""
    serialized = probatio.to_field_list(
        mqtt_presence_schema(current, EXTERNAL, enabled=True),
        custom_serializer=cv.custom_serializer,
    )
    return {field["name"]: field for field in serialized}


def _auth(user=None, valid: bool = False, exists: bool = False):
    hass = MagicMock()
    hass.auth.async_get_user_by_credentials = AsyncMock(return_value=user)
    hass.auth.async_create_user = AsyncMock(return_value=MagicMock(id="new"))
    hass.auth.async_link_user = AsyncMock()
    hass.auth.async_remove_user = AsyncMock()
    provider = MagicMock()
    provider.async_get_or_create_credentials = AsyncMock(return_value="creds")
    provider.async_validate_login = AsyncMock(
        side_effect=None if valid else auth_ha.InvalidAuth
    )
    provider.async_add_auth = AsyncMock(
        side_effect=auth_ha.InvalidUser if exists else None
    )
    provider.async_change_password = AsyncMock()
    provider.async_remove_auth = AsyncMock(side_effect=auth_ha.InvalidUser)
    patcher = patch.object(auth_ha, "async_get_provider", return_value=provider)
    return hass, provider, patcher


def _entry(options):
    entry = MagicMock()
    entry.title = "router"
    entry.options = options
    return entry


def _options_flow(hass, options):
    from custom_components.openwrt.config_flow import OpenWrtOptionsFlow

    entry = MagicMock()
    entry.entry_id = "e"
    entry.title = "kitchen"
    entry.data = {"host": "192.0.2.1"}
    entry.options = options
    flow = OpenWrtOptionsFlow(entry)
    flow.hass = hass
    flow._permissions = MagicMock(write_mqtt=True)
    hass.data.setdefault(DOMAIN, {})
    return flow


async def test_release_deletes_a_login_stored_with_presence_off() -> None:
    """A failed deploy can't revive the stored login of an entry with presence off."""
    hass = MagicMock()
    owner = _entry({**MANAGED_OPTIONS, CONF_MQTT_PRESENCE: False})
    hass.config_entries.async_entries = MagicMock(return_value=[owner])
    with (
        patch.object(mqtt_broker, "async_ensure_broker_user", AsyncMock()) as ensure,
        patch.object(mqtt_broker, "async_remove_broker_user", AsyncMock()) as remove,
    ):
        await mqtt_broker.async_release_broker_user(hass, USERNAME)
    ensure.assert_not_awaited()
    remove.assert_awaited_once_with(hass, USERNAME)


@pytest.mark.parametrize(
    ("source", "saved"),
    [("user", {}), ("reconfigure", MANAGED_OPTIONS)],
    ids=["setup", "reconfigure"],
)
async def test_presence_off_saves_the_saved_login_not_the_failed_one(
    hass, source: str, saved: dict
) -> None:
    """Unticking presence after a failed deploy keeps the entry's own login."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {"source": source}
    flow._get_reconfigure_entry = MagicMock(return_value=_entry(saved))
    # Left by the failed deploy of a new managed login.
    flow._data = {
        "host": "192.0.2.1",
        CONF_MQTT_PRESENCE: True,
        CONF_MQTT_BROKER: "192.0.2.10",
        CONF_MQTT_MANAGED: True,
        CONF_MQTT_USERNAME: "openwrt-new",
        CONF_MQTT_PASSWORD: OLD_PASSWORD,
    }
    with (
        patch(
            "custom_components.openwrt.flows.features.async_get_broker_defaults",
            AsyncMock(return_value=MANAGED),
        ),
        patch.object(flow, "_create_entry", AsyncMock()) as create,
    ):
        await flow.async_step_mqtt_presence({CONF_MQTT_PRESENCE: False})
    create.assert_awaited_once()
    login = {
        k: flow._data[k]
        for k in (
            CONF_MQTT_BROKER,
            CONF_MQTT_MANAGED,
            CONF_MQTT_USERNAME,
            CONF_MQTT_PASSWORD,
        )
        if k in flow._data
    }
    assert login == {k: v for k, v in saved.items() if k != CONF_MQTT_PRESENCE}
    assert flow._data[CONF_MQTT_PRESENCE] is False


async def test_options_deployment_saves_the_options_itself(hass) -> None:
    """A closed dialog never resumes the flow, so the shielded work saves them."""
    flow = _options_flow(hass, MANAGED_OPTIONS)
    flow._options = dict(MANAGED_OPTIONS, **{CONF_MQTT_PASSWORD: OLD_PASSWORD})
    hass.config_entries.async_update_entry = MagicMock(return_value=True)
    hass.config_entries.async_schedule_reload = MagicMock()
    base = "custom_components.openwrt.flows.options_mqtt"
    with (
        patch(f"{base}.async_ensure_broker_user", AsyncMock()),
        patch(
            "custom_components.openwrt.config_flow.create_client",
            MagicMock(return_value=AsyncMock()),
        ),
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_deploy_mqtt_presence",
            AsyncMock(return_value=(True, None)),
        ),
    ):
        await flow._async_deploy_mqtt_presence()

    hass.config_entries.async_update_entry.assert_called_once_with(
        flow._config_entry, options=flow._options
    )
    # The flow's own save finds nothing changed, so it would not reload
    hass.config_entries.async_schedule_reload.assert_called_once_with(
        flow._config_entry.entry_id
    )
