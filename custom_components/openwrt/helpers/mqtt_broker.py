"""Find the MQTT broker and manage the broker login used by MQTT presence.

When Home Assistant's MQTT integration talks to the Mosquitto broker app, the app
accepts Home Assistant users as MQTT logins (its auth plugin asks the Supervisor,
which asks Core's ``homeassistant`` auth provider). So a login for a router is a
Home Assistant user: created here, kept in the config entry, written to the
router, and recreated whenever it goes missing. Other brokers can't be
administered from here; for those the flow only pre-fills the address.
"""

from __future__ import annotations

import contextlib
import ipaddress
import logging
import secrets
import socket
from dataclasses import dataclass

from homeassistant.components import network
from homeassistant.core import HomeAssistant
from homeassistant.util import slugify

from ..const import (
    CONF_MQTT_MANAGED,
    CONF_MQTT_PASSWORD,
    CONF_MQTT_PRESENCE,
    CONF_MQTT_USERNAME,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

# Hostname the Supervisor gives the Mosquitto broker app (slug core_mosquitto).
# It resolves only inside Home Assistant's own network, never on the router.
MOSQUITTO_APP_HOST = "core-mosquitto"


@dataclass(frozen=True)
class BrokerDefaults:
    """What the router should connect to, as far as Home Assistant knows."""

    broker: str
    port: int
    # True when Home Assistant can create the broker login itself.
    managed: bool


async def _async_ha_address_for(hass: HomeAssistant, router_host: str) -> str:
    """Return Home Assistant's address on the route to the router."""
    try:
        target = str(ipaddress.ip_address(router_host))
    except ValueError:
        try:
            target = await hass.async_add_executor_job(
                socket.gethostbyname, router_host
            )
        except OSError:
            return await network.async_get_source_ip(hass)
    return await network.async_get_source_ip(hass, target)


def _is_loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


async def async_get_broker_defaults(
    hass: HomeAssistant, router_host: str
) -> BrokerDefaults | None:
    """Read Home Assistant's MQTT entry and translate it for the router."""
    entries = hass.config_entries.async_entries("mqtt")
    if not entries:
        return None
    data = entries[0].data
    broker = str(data.get("broker") or "")
    port = int(data.get("port") or 1883)
    managed = broker == MOSQUITTO_APP_HOST and "hassio" in hass.config.components
    if managed or _is_loopback(broker):
        try:
            broker = await _async_ha_address_for(hass, router_host)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Could not find Home Assistant's address: %s", err)
            return None
    return BrokerDefaults(broker=broker, port=port, managed=managed)


def generate_broker_username(name: str) -> str:
    """Return a new, recognisable and unique username for one router."""
    return f"openwrt-{slugify(name, separator='-')[:24]}-{secrets.token_hex(2)}"


def generate_broker_password() -> str:
    """Return a new random password."""
    return secrets.token_urlsafe(24)


async def async_ensure_broker_user(
    hass: HomeAssistant, username: str, password: str, name: str
) -> None:
    """Make the broker login exist, with this password, on its own user.

    The user has no groups (no rights in Home Assistant) and may only log in from
    the local network. Calling it again repairs a deleted user or changed password.
    """
    from homeassistant.auth.providers import homeassistant as auth_ha

    provider = auth_ha.async_get_provider(hass)
    credentials = await provider.async_get_or_create_credentials({"username": username})
    user = await hass.auth.async_get_user_by_credentials(credentials)
    if user is None:
        user = await hass.auth.async_create_user(name, group_ids=[], local_only=True)
        _LOGGER.info("Created Home Assistant user %s for MQTT presence", username)

    try:
        await provider.async_validate_login(username, password)
    except auth_ha.InvalidAuth:
        try:
            await provider.async_add_auth(username, password)
        except auth_ha.InvalidUser:
            await provider.async_change_password(username, password)

    await hass.auth.async_link_user(user, credentials)


async def async_remove_broker_user(hass: HomeAssistant, username: str) -> None:
    """Delete the broker login and its user, if they still exist."""
    from homeassistant.auth.providers import homeassistant as auth_ha

    provider = auth_ha.async_get_provider(hass)
    credentials = await provider.async_get_or_create_credentials({"username": username})
    if user := await hass.auth.async_get_user_by_credentials(credentials):
        await hass.auth.async_remove_user(user)
        _LOGGER.info("Removed Home Assistant user %s for MQTT presence", username)
        return
    with contextlib.suppress(auth_ha.InvalidUser):
        await provider.async_remove_auth(username)


async def async_release_broker_user(hass: HomeAssistant, username: str) -> None:
    """Undo ``async_ensure_broker_user`` after a deployment that failed.

    A login a saved entry still uses (reconfigure, or a failed password renewal)
    gets that entry's stored password back, so the router keeps working. A login
    no entry uses, including one stored by an entry with presence off, is
    deleted.
    """
    for entry in hass.config_entries.async_entries(DOMAIN):
        options = entry.options
        if (
            options.get(CONF_MQTT_PRESENCE)
            and options.get(CONF_MQTT_MANAGED)
            and options.get(CONF_MQTT_USERNAME) == username
        ):
            await async_ensure_broker_user(
                hass,
                username,
                options[CONF_MQTT_PASSWORD],
                broker_user_display_name(entry.title),
            )
            return
    await async_remove_broker_user(hass, username)


def broker_user_display_name(router_name: str) -> str:
    """Name of the Home Assistant user, as shown under Settings > People."""
    return f"OpenWrt MQTT presence ({router_name})"
