"""Orphaned device cleanup helpers for OpenWrt device registry sync."""

from __future__ import annotations

import logging
import re
from typing import Any

from homeassistant.const import CONF_HOST
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from ..api.base import OpenWrtData
from ..const import (
    CONF_MQTT_PRESENCE,
    CONF_TRACK_DEVICES,
    DEFAULT_TRACK_DEVICES,
    DOMAIN,
)
from ..helpers import (
    _lookup_device,
    format_ap_device_id,
    format_radio_device_id,
    is_random_mac,
)

_LOGGER = logging.getLogger(__name__)


def cleanup_orphaned_devices(
    coord: Any,
    device_registry: dr.DeviceRegistry,
    data: OpenWrtData,
    ap_info: dict[str, tuple[str, str]],
    radio_info: dict[str, str],
    skip_random: bool,
) -> None:
    """Remove orphaned, ghost, and untracked devices belonging to this entry."""
    active_identifiers = {(DOMAIN, coord.router_id)}
    for stable_id in ap_info.keys():
        active_identifiers.add(
            (DOMAIN, format_ap_device_id(coord.router_id, stable_id))
        )
    for radio in radio_info:
        active_identifiers.add((DOMAIN, format_radio_device_id(coord.router_id, radio)))

    # Kept for async_remove_config_entry_device, which must refuse to delete
    # a device this entry is still providing.
    coord.active_device_identifiers = active_identifiers

    _LOGGER.debug(
        "Starting deep device registry cleanup for %s active identifiers",
        len(active_identifiers),
    )

    # A client device is created by its tracker entity, but outlives it: once
    # the entity is gone (removed by hand, or never recreated because the MAC
    # fell outside the whitelist) the device stays behind with nothing on it.
    # Only sweep these while a whitelist is in force -- without one every
    # client is fair game and the device will be refilled on the next poll.
    whitelist = None
    if coord.config_entry.options.get(
        CONF_TRACK_DEVICES, DEFAULT_TRACK_DEVICES
    ) or coord.config_entry.options.get(CONF_MQTT_PRESENCE, False):
        whitelist = coord._async_get_tracked_devices_whitelist()
    entity_registry = er.async_get(coord.hass)
    untracked_client_devices: list[dr.DeviceEntry] = []

    devices_to_remove = []
    # Iterate over all devices for this config entry
    for dev in dr.async_entries_for_config_entry(
        device_registry, coord.config_entry.entry_id
    ):
        # Check if any identifier belonging to our domain matches this router
        is_ours = False
        is_tracked_device = False
        tracked_mac = None

        for ident in dev.identifiers:
            if ident[0] == DOMAIN:
                ident_str = str(ident[1])
                norm_ident = ident_str.replace(":", "").lower()
                norm_router_id = coord.router_id.replace(":", "").lower()
                norm_host = str(coord.config_entry.data.get(CONF_HOST, "")).lower()
                norm_unique_id = (
                    str(coord.config_entry.unique_id or "").replace(":", "").lower()
                )

                if (
                    ident_str == coord.router_id
                    or ident_str == coord.config_entry.data.get(CONF_HOST)
                    or ident_str == coord.config_entry.unique_id
                    or ident_str.startswith(f"{coord.router_id}_")
                    or norm_ident == norm_router_id
                    or (norm_host and norm_ident == norm_host)
                    or (norm_unique_id and norm_ident == norm_unique_id)
                    or norm_ident.startswith(f"{norm_router_id}_")
                    or (norm_unique_id and norm_ident.startswith(f"{norm_unique_id}_"))
                ):
                    is_ours = True
                elif re.match(r"^([0-9a-f]{2}:){5}[0-9a-f]{2}$", ident_str):
                    is_tracked_device = True
                    tracked_mac = ident_str

        if not is_ours and not is_tracked_device:
            continue

        # If it's one of our currently active APs or the router itself, keep it
        is_active = False
        if is_ours:
            for ident in dev.identifiers:
                if ident[0] == DOMAIN:
                    norm_id = str(ident[1]).replace(":", "").lower()
                    if any(
                        str(act[1]).replace(":", "").lower() == norm_id
                        for act in active_identifiers
                    ):
                        is_active = True
                        break
        if is_active:
            continue

        if (
            whitelist
            and is_tracked_device
            and tracked_mac
            and tracked_mac.lower() not in whitelist
            and not any(
                ent.config_entry_id == coord.config_entry.entry_id
                for ent in er.async_entries_for_device(
                    entity_registry, dev.id, include_disabled_entities=True
                )
            )
        ):
            _LOGGER.info(
                "Removing untracked client device '%s' (id: %s): not in "
                "tracked_devices and no entities left",
                dev.name,
                dev.id,
            )
            untracked_client_devices.append(dev)
            continue

        # Identify if this is an Access Point device (old or new style)
        # We also check the model and name as a fallback for old/migrated installations
        raw_name = getattr(dev, "name", None)
        dev_name: str = str(raw_name) if isinstance(raw_name, str) else ""
        if not dev_name:
            mock_name = getattr(dev, "_mock_name", None)
            if isinstance(mock_name, str):
                dev_name = mock_name
        is_ap_related = (
            any(
                "_ap_" in str(ident[1])
                for ident in dev.identifiers
                if ident[0] == DOMAIN
            )
            or dev.model in ("Access Point", "Wireless SSID")
            or dev_name.startswith("AP ")
        )
        # Ghost names are unconfigured or legacy placeholder names (e.g., default_radio0, wifinet0, or bare 'radio').
        # Legitimate SSIDs containing those words (e.g., 'SSID my_wifinet') and physical radios ('radio0', '2.4 GHz')
        # must not be treated as ghosts.
        is_ghost_name = bool(
            re.match(
                r"^(?:(?:SSID|AP)\s+)?(default_radio\d*|wifinet\d*|radio)(?:\s+\([^)]+\))?$",
                dev_name,
                re.IGNORECASE,
            )
        )

        # Identify if this is a randomized MAC device and skip_random is enabled
        is_random_tracked = False
        if skip_random and is_tracked_device and tracked_mac:
            if is_random_mac(tracked_mac):
                is_random_tracked = True

        # Outage & reboot resilience guard:
        # 1. Never purge legitimate AP or radio devices when wireless data is empty (reboot / wifi restart).
        # 2. Never purge legitimate named SSIDs or physical radios; only remove ghost names.
        if is_ap_related or dev.model in (
            "Access Point",
            "Wireless SSID",
            "Wireless Radio",
        ):
            if not is_ghost_name and not (data.wireless_interfaces and ap_info):
                continue

        # 3. Do not remove a physical radio device solely because another AP is active.
        #    Preserve legitimate physical radio devices (e.g., radio0, 2.4 GHz).
        if dev.model == "Wireless Radio" or any(
            "_radio_" in str(ident[1])
            for ident in dev.identifiers
            if ident[0] == DOMAIN
        ):
            if not is_ghost_name:
                continue

        if is_ap_related or is_ghost_name or is_random_tracked:
            _LOGGER.info(
                "Removing orphaned/ghost/randomized device '%s' (id: %s, identifiers: %s)",
                dev_name or dev.id,
                dev.id,
                dev.identifiers,
            )
            devices_to_remove.append(dev.id)

    # Get the ID of our main router device to use as a fallback for orphans
    router_dev = _lookup_device(
        device_registry,
        (DOMAIN, coord.router_id),
        coord.config_entry.entry_id,
    )
    router_dev_id = router_dev.id if router_dev else None

    # Build a mapping of via_device_id to find children efficiently without nested loops
    via_map: dict[str, list[Any]] = {}
    if router_dev_id:
        for other_dev in dr.async_entries_for_config_entry(
            device_registry, coord.config_entry.entry_id
        ):
            if other_dev and other_dev.via_device_id:
                via_map.setdefault(other_dev.via_device_id, []).append(other_dev)

    for dev_id in devices_to_remove:
        if router_dev_id and dev_id in via_map:
            for child in via_map[dev_id]:
                _LOGGER.info(
                    "Redirecting device '%s' via_device_id to router before removing ghost AP",
                    child.name,
                )
                device_registry.async_update_device(
                    child.id, via_device_id=router_dev_id
                )

        device_registry.async_remove_device(dev_id)

    # Since HA 2026.9 a device belongs to exactly one config entry, so ours can
    # simply be removed. Before that the same MAC could be one device shared with
    # another router or integration; there, only detach this entry from it.
    # (Reading config_entries on a single-owner device logs a deprecation.)
    for dev in untracked_client_devices:
        if getattr(dev, "config_entry_id", None) is None and set(
            getattr(dev, "config_entries", ())
        ) - {coord.config_entry.entry_id}:
            device_registry.async_update_device(
                dev.id, remove_config_entry_id=coord.config_entry.entry_id
            )
        else:
            device_registry.async_remove_device(dev.id)
