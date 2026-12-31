"""The OpenWrt integration.

Provides deep integration with OpenWrt routers including:
- System monitoring (CPU, memory, storage, temperature)
- Network monitoring (interfaces, bandwidth, connected devices)
- Wireless management (WPS, radio control)
- Device tracking
- Firmware update detection (official & custom builds)
- Service management
- Remote commands
"""

from __future__ import annotations

import asyncio
import contextlib
import importlib
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, EVENT_HOMEASSISTANT_STOP
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .api import AUTH_ERRORS
from .api.luci_rpc import LuciRpcError
from .api.ssh import SshError
from .api.ubus import UbusError
from .const import (
    CONF_ENABLE_NETFLOW_RECEIVER,
    CONF_ENABLE_SYSLOG_RECEIVER,
    CONF_MQTT_MANAGED,
    CONF_MQTT_PASSWORD,
    CONF_MQTT_PRESENCE,
    CONF_MQTT_USERNAME,
    CONF_NETFLOW_PORT,
    CONF_SHOW_IN_SIDEBAR,
    CONF_SYSLOG_ALL_MESSAGES,
    CONF_SYSLOG_PORT,
    DATA_CLIENT,
    DATA_COORDINATOR,
    DATA_PUSH_MANAGER,
    DEFAULT_NETFLOW_PORT,
    DEFAULT_SHOW_IN_SIDEBAR,
    DEFAULT_SYSLOG_PORT,
    DOMAIN,
    PLATFORMS,
    SERVICE_REBOOT,
)
from .coordinator import OpenWrtDataCoordinator, create_client
from .frontend import async_setup_frontend
from .ha_sentinel_discovery import async_register_with_ha_sentinel
from .helpers.mqtt_broker import (
    async_ensure_broker_user,
    async_remove_broker_user,
    broker_user_display_name,
)
from .llm_api import async_setup_llm_api
from .pii_migration import async_sanitize_entry_and_registry
from .push_receiver import OpenWrtPushManager
from .services import register_services
from .ws_api import async_setup_ws_api

_register_services = register_services

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

_LOGGER = logging.getLogger(__name__)

type OpenWrtConfigEntry = ConfigEntry


async def async_setup(hass: HomeAssistant, config: dict[str, Any]) -> bool:
    async_setup_ws_api(hass)
    """Set up integration."""
    # Prune legacy auth_failed and orphaned repairs belonging to deleted config entries.
    from .repairs import async_prune_orphaned_repairs

    async_prune_orphaned_repairs(hass)
    return True


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate entry."""
    _LOGGER.debug("Migrating from version %s", entry.version)

    if entry.version == 1:
        # Version 2 uses MAC address as unique_id instead of IP
        client = create_client(hass, dict(entry.data))
        try:
            await client.connect()
            device_info = await client.get_device_info()

            if device_info.mac_address:
                new_unique_id = dr.format_mac(device_info.mac_address)
                hass.config_entries.async_update_entry(
                    entry,
                    unique_id=new_unique_id,
                    version=2,
                )
                _LOGGER.info(
                    "Migrated OpenWrt entry %s to version 2 (MAC: %s)",
                    entry.entry_id,
                    new_unique_id,
                )
            else:
                hass.config_entries.async_update_entry(entry, version=2)
                _LOGGER.warning(
                    "Could not get MAC for %s migration. Version bumped.",
                    entry.entry_id,
                )
        except Exception as err:
            _LOGGER.exception("Migration failed for %s: %s", entry.entry_id, err)
            return False
        finally:
            await client.disconnect()

    return True


def _async_migrate_entity_units(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Clear stale unit_of_measurement overrides that came from old integration versions.

    When native_unit_of_measurement changes in code, Home Assistant may have
    the old unit cached as a registry override. Clearing these overrides forces
    HA to re-read the current unit from the entity on the next state write.
    """
    ent_reg = er.async_get(hass)
    entries = er.async_entries_for_config_entry(ent_reg, entry.entry_id)

    # Keys whose units we have deliberately changed between versions.
    # Clearing the override (unit_of_measurement = None) makes HA use the
    # integration's native_unit_of_measurement again.
    stale_unit_keys = {
        # Uptime: was UnitOfTime.MINUTES, now UnitOfTime.SECONDS
        "_uptime",
        # Storage: was raw bytes (no explicit unit), now UnitOfInformation.MEGABYTES
        "_storage_free_",
        "_storage_used_",
        "_storage_total_",
        "_filesystem_free",
    }

    for ent in entries:
        if ent.domain != "sensor":
            continue
        uid = ent.unique_id or ""
        if any(key in uid for key in stale_unit_keys):
            # Only clear if there IS a stored override (unit_of_measurement != None)
            if ent.unit_of_measurement is not None:
                _LOGGER.debug(
                    "Clearing stale unit override '%s' for entity %s",
                    ent.unit_of_measurement,
                    ent.entity_id,
                )
                ent_reg.async_update_entity(
                    ent.entity_id,
                    unit_of_measurement=None,
                )


async def _async_cleanup_disabled_features(
    hass: HomeAssistant, entry: ConfigEntry
) -> None:
    """Remove entities and devices from disabled features from registries."""
    from .const import (
        CONF_ENABLE_FIREWALL,
        CONF_ENABLE_LED,
        CONF_ENABLE_LOAD,
        CONF_ENABLE_NLBWMON_SENSORS,
        CONF_ENABLE_SERVICES,
        CONF_ENABLE_SNORT_SENSORS,
        CONF_ENABLE_SQM,
        CONF_ENABLE_VPN,
        CONF_TRACK_DEVICES,
        DEFAULT_TRACK_DEVICES,
    )

    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)

    track_devices = entry.options.get(CONF_TRACK_DEVICES, DEFAULT_TRACK_DEVICES)
    enable_led = entry.options.get(CONF_ENABLE_LED, False)
    enable_firewall = entry.options.get(CONF_ENABLE_FIREWALL, False)
    enable_services = entry.options.get(CONF_ENABLE_SERVICES, False)
    enable_vpn = entry.options.get(CONF_ENABLE_VPN, False)
    enable_sqm = entry.options.get(CONF_ENABLE_SQM, False)
    enable_load = entry.options.get(CONF_ENABLE_LOAD, False)
    enable_nlbwmon = entry.options.get(CONF_ENABLE_NLBWMON_SENSORS, False)
    enable_snort = entry.options.get(CONF_ENABLE_SNORT_SENSORS, False)

    # 1. Clean up entities of disabled features
    entity_entries = er.async_entries_for_config_entry(ent_reg, entry.entry_id)
    for ent in entity_entries:
        should_remove = False
        ent_unique_id = ent.unique_id or ""

        if not track_devices:
            if (
                ent.domain == "device_tracker"
                or "_wol" in ent_unique_id
                or "_kick_" in ent_unique_id
                or "_access_" in ent_unique_id
            ):
                should_remove = True

        if not enable_led and "_led_" in ent_unique_id:
            should_remove = True

        if not enable_firewall and "_firewall_" in ent_unique_id:
            should_remove = True

        if not enable_services and "_service_" in ent_unique_id:
            should_remove = True

        if not enable_vpn and ("_wg_" in ent_unique_id or "_tsvpn_" in ent_unique_id):
            should_remove = True

        if not enable_sqm and "_sqm_" in ent_unique_id:
            should_remove = True

        if not enable_load and "_load_" in ent_unique_id:
            should_remove = True

        if not enable_nlbwmon and "_nlbwmon_" in ent_unique_id:
            should_remove = True

        if not enable_snort and "_snort_" in ent_unique_id:
            should_remove = True

        if should_remove:
            _LOGGER.info(
                "Removing entity %s of disabled feature (unique_id=%s)",
                ent.entity_id,
                ent_unique_id,
            )
            with contextlib.suppress(KeyError):
                ent_reg.async_remove(ent.entity_id)

    # 2. Clean up device registry for tracked devices if device tracking is disabled
    if not track_devices:
        entry_unique_id = entry.unique_id
        if entry_unique_id and len(entry_unique_id.replace(":", "")) == 12:
            router_id = dr.format_mac(entry_unique_id)
        elif entry_unique_id:
            router_id = entry_unique_id
        else:
            router_id = str(entry.data[CONF_HOST])

        for dev in dr.async_entries_for_config_entry(dev_reg, entry.entry_id):
            is_router_or_ap = False
            for identifier in dev.identifiers:
                if identifier[0] == DOMAIN:
                    ident_str = str(identifier[1])
                    norm_ident = ident_str.replace(":", "").lower()
                    norm_router_id = (
                        router_id.replace(":", "").lower()
                        if isinstance(router_id, str)
                        else ""
                    )
                    norm_host = (
                        str(entry.data.get(CONF_HOST, "")).replace(":", "").lower()
                    )

                    if (
                        ident_str == router_id
                        or norm_ident == norm_router_id
                        or norm_ident == norm_host
                        or "_ap_" in ident_str
                        or "_ra" in ident_str
                    ):
                        is_router_or_ap = True
                        break
            if not is_router_or_ap:
                _LOGGER.info(
                    "Removing tracked client device %s (%s) because device tracking is disabled",
                    dev.name,
                    dev.id,
                )
                dev_reg.async_remove_device(dev.id)


async def _async_repair_broker_user(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Recreate the managed MQTT login if it was deleted or its password changed.

    The router keeps the credentials stored in the entry, so restoring them on
    Home Assistant's side is enough; the router is not touched.
    """
    options = entry.options
    if not (options.get(CONF_MQTT_PRESENCE) and options.get(CONF_MQTT_MANAGED)):
        return
    try:
        await async_ensure_broker_user(
            hass,
            options[CONF_MQTT_USERNAME],
            options[CONF_MQTT_PASSWORD],
            broker_user_display_name(entry.title),
        )
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Could not check the MQTT presence login: %s", err)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up from a config entry."""
    await async_sanitize_entry_and_registry(
        hass,
        entry,
        "OpenWrt Router",
        pii_pattern=r"(?i)\.tailnet\.|\.ts\.net\b|\b\d{1,3}(?:\.\d{1,3}){3}\b",
    )
    await _async_repair_broker_user(hass, entry)
    client = create_client(hass, {**entry.data, **entry.options})
    coordinator = OpenWrtDataCoordinator(hass, entry, client)

    # Clear any stale unit_of_measurement overrides from previous versions
    _async_migrate_entity_units(hass, entry)

    push_manager = OpenWrtPushManager(
        hass=hass,
        entry=entry,
        host=str(entry.data.get("host", "")),
        enable_syslog=bool(entry.options.get(CONF_ENABLE_SYSLOG_RECEIVER, False)),
        syslog_port=int(entry.options.get(CONF_SYSLOG_PORT, DEFAULT_SYSLOG_PORT)),
        syslog_all_messages=bool(entry.options.get(CONF_SYSLOG_ALL_MESSAGES, False)),
        enable_netflow=bool(entry.options.get(CONF_ENABLE_NETFLOW_RECEIVER, False)),
        netflow_port=int(entry.options.get(CONF_NETFLOW_PORT, DEFAULT_NETFLOW_PORT)),
    )
    # Also closes the ports when the rest of the setup fails. Home Assistant does
    # not unload entries when it stops, so that needs its own listener.
    entry.async_on_unload(push_manager.async_stop)
    entry.async_on_unload(
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, push_manager.async_stop)
    )
    await push_manager.async_start()

    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = {
        DATA_COORDINATOR: coordinator,
        DATA_CLIENT: client,
        DATA_PUSH_MANAGER: push_manager,
    }

    await coordinator._async_setup()

    # Pre-import platforms in the background to avoid blocking the event loop
    # during async_forward_entry_setups which calls sync import_module
    async def _import_platform(platform: str) -> None:
        try:
            await hass.async_add_import_executor_job(
                importlib.import_module,
                f"custom_components.{DOMAIN}.{platform}",
            )
        except Exception:
            _LOGGER.debug("Could not pre-import platform %s", platform)

    await asyncio.gather(*(_import_platform(platform) for platform in PLATFORMS))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(
        await async_setup_frontend(
            hass,
            show_in_sidebar=bool(
                entry.options.get(CONF_SHOW_IN_SIDEBAR, DEFAULT_SHOW_IN_SIDEBAR)
            ),
        )
    )
    async_setup_ws_api(hass)
    if (unload_llm := await async_setup_llm_api(hass)) is not None:
        entry.async_on_unload(unload_llm)

    if not hass.services.has_service(DOMAIN, SERVICE_REBOOT):
        register_services(hass)

    async def _async_initial_sync() -> None:
        try:
            await client.connect()
        except AUTH_ERRORS as err:
            _LOGGER.error(
                "Authentication failed for OpenWrt %s: %s",
                entry.data[CONF_HOST],
                err,
            )
            entry.async_start_reauth(hass)
            return
        except (UbusError, LuciRpcError, SshError, Exception) as err:
            _LOGGER.warning(
                "Initial connection to OpenWrt %s failed (%s); coordinator will retry",
                entry.data[CONF_HOST],
                err,
            )
            return

        await coordinator.async_refresh()
        await _async_cleanup_disabled_features(hass, entry)

    entry.async_create_background_task(
        hass,
        _async_initial_sync(),
        f"{DOMAIN}_initial_sync_{entry.entry_id}",
    )

    entry.async_create_background_task(
        hass,
        async_register_with_ha_sentinel(hass, entry),
        f"{entry.domain}_ha_sentinel_discovery",
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: OpenWrtConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

    if unload_ok:
        entry_data = hass.data[DOMAIN].pop(entry.entry_id)
        coordinator: OpenWrtDataCoordinator = entry_data[DATA_COORDINATOR]
        await coordinator.async_shutdown()

    return unload_ok


# Longest a removed entry waits for its router, disconnect included.
REMOVE_ENTRY_ROUTER_TIMEOUT = 60


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Undo MQTT presence and delete entry-scoped repairs when the router is removed."""
    from .repairs import async_delete_entry_repairs

    async_delete_entry_repairs(hass, entry.entry_id)
    if entry.options.get(CONF_MQTT_MANAGED) and entry.options.get(CONF_MQTT_USERNAME):
        await async_remove_broker_user(hass, entry.options[CONF_MQTT_USERNAME])
    if not entry.options.get(CONF_MQTT_PRESENCE):
        return
    from .helpers.mqtt_presence import async_remove_mqtt_presence

    # Best effort: the router may be offline, and removal must not hang on it.
    client = create_client(hass, dict(entry.data))
    try:
        async with asyncio.timeout(REMOVE_ENTRY_ROUTER_TIMEOUT):
            try:
                await client.connect()
                await async_remove_mqtt_presence(client)
            finally:
                await client.disconnect()
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Could not remove the MQTT presence scripts: %s", err)


async def async_remove_config_entry_device(
    hass: HomeAssistant,
    entry: OpenWrtConfigEntry,
    device_entry: dr.DeviceEntry,
) -> bool:
    """Allow removing a device this entry no longer provides.

    Refuses the router itself, its current radio and SSID devices, any client the
    entry is tracking right now, and any device that still carries one of this
    entry's entities -- those would be recreated on the next poll, or lose a live
    entity until the entry is reloaded.
    """
    entry_data = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if not entry_data:
        return True
    coordinator: OpenWrtDataCoordinator = entry_data[DATA_COORDINATOR]

    if device_entry.identifiers & coordinator.active_device_identifiers:
        return False

    # An offline client keeps its tracker (whitelisted, or remembered in the
    # device history), so being absent from the poll does not make it stale.
    ent_reg = er.async_get(hass)
    if any(
        ent.config_entry_id == entry.entry_id
        for ent in er.async_entries_for_device(
            ent_reg, device_entry.id, include_disabled_entities=True
        )
    ):
        return False

    if coordinator.data:
        tracked_macs = {
            d.mac.lower() for d in coordinator.data.connected_devices if d.mac
        }
        tracked_macs.update(
            lease.mac.lower() for lease in coordinator.data.dhcp_leases if lease.mac
        )
        if any(
            ident[0] == DOMAIN and str(ident[1]).lower() in tracked_macs
            for ident in device_entry.identifiers
        ):
            return False

    return True
