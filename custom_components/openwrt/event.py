"""Event platform for OpenWrt integration.

Fires events when new devices connect to the network or existing
devices disconnect. Uses the HA event entity model (2023.8+).
"""

from __future__ import annotations

import logging

from typing import Any

from homeassistant.components.event import EventDeviceClass, EventEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    CONF_TRACK_DEVICES,
    DATA_COORDINATOR,
    DEFAULT_TRACK_DEVICES,
    DOMAIN,
)
from .coordinator import OpenWrtDataCoordinator

_LOGGER = logging.getLogger(__name__)
KNOWN_MACS_STORE_VERSION = 1


def _all_devices(data: Any) -> list[Any]:
    """Return every client passing internal filters, ignoring the tracking whitelist."""
    return list(data.all_connected_devices or data.connected_devices)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up event entities."""
    coordinator: OpenWrtDataCoordinator = hass.data[DOMAIN][entry.entry_id][
        DATA_COORDINATOR
    ]

    track_devices = entry.options.get(
        CONF_TRACK_DEVICES,
        entry.data.get(CONF_TRACK_DEVICES, DEFAULT_TRACK_DEVICES),
    )

    tracked_events: set[str] = set()

    @callback
    def _async_add_new_entities() -> None:
        """Add new entities."""
        if not coordinator.data:
            return

        if not track_devices:
            return

        new_entities: list[OpenWrtNewDeviceEvent] = []
        perms = coordinator.data.permissions

        # New Device event requires reading network/wireless to see connections
        if perms.read_network or perms.read_wireless:
            key = "new_device_event"
            if key not in tracked_events:
                tracked_events.add(key)
                new_entities.append(OpenWrtNewDeviceEvent(coordinator, entry))

        if new_entities:
            async_add_entities(new_entities)

    # Initial discovery and listener registration
    _async_add_new_entities()
    entry.async_on_unload(coordinator.async_add_listener(_async_add_new_entities))


class OpenWrtNewDeviceEvent(CoordinatorEntity[OpenWrtDataCoordinator], EventEntity):
    """Event entity that fires when a new device connects to the network."""

    _attr_has_entity_name = True
    _attr_name = "New Device"
    _attr_translation_key = "new_device"
    _attr_device_class = EventDeviceClass.BUTTON
    _attr_event_types = [
        "new_device_connected",
        "device_connected",
        "device_disconnected",
    ]

    def __init__(
        self,
        coordinator: OpenWrtDataCoordinator,
        entry: ConfigEntry,
    ) -> None:
        """Initialize."""
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_new_device_event"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.unique_id or entry.data[CONF_HOST])},
        }
        # mac -> last_seen_connected_timestamp
        self._connected_macs: dict[str, float] = {}
        self._initialized = False
        # Track every MAC this entry has ever seen independently of coordinator._device_history,
        # which is updated inside _async_update_data() before listeners run.
        self._known_macs: set[str] = set()
        self._known_store: Store[list[str]] = Store(
            coordinator.hass,
            KNOWN_MACS_STORE_VERSION,
            f"{DOMAIN}_{entry.entry_id}_known_macs",
        )

        # Populate initial connected MACs
        if coordinator.data:
            current_time = coordinator.hass.loop.time()
            for device in _all_devices(coordinator.data):
                if device.mac and device.connected:
                    self._connected_macs[device.mac] = current_time
            self._initialized = True

    async def async_added_to_hass(self) -> None:
        """Load persisted known MACs before listening to coordinator updates."""
        stored = await self._known_store.async_load()
        if isinstance(stored, list):
            self._known_macs = {m.lower() for m in stored if isinstance(m, str)}
            self._connected_macs = {
                m: t
                for m, t in self._connected_macs.items()
                if m.lower() in self._known_macs
            }
        else:
            # First run: seed with everything already seen so existing clients aren't announced.
            self._known_macs = {m.lower() for m in self._connected_macs}
            self._known_macs |= {m.lower() for m in self.coordinator._device_history}
            self._known_macs |= {
                m.lower()
                for m in self.hass.data.get(DOMAIN, {}).get("hostname_registry", {})
                if isinstance(m, str)
            }
            self._known_store.async_delay_save(lambda: sorted(self._known_macs), 0)
        await super().async_added_to_hass()

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        if self.coordinator.data is None:
            super()._handle_coordinator_update()
            return

        devices = _all_devices(self.coordinator.data)
        current_time = self.coordinator.hass.loop.time()
        current_connected: set[str] = set()
        for device in devices:
            if device.mac and device.connected:
                current_connected.add(device.mac)

        if not self._initialized:
            for mac in current_connected:
                self._connected_macs[mac] = current_time
            self._initialized = True
            super()._handle_coordinator_update()
            return

        # New connections
        for mac in current_connected:
            if mac not in self._connected_macs:
                device_info = next(
                    (d for d in devices if d.mac == mac),
                    None,
                )
                if device_info:
                    # Determine if it's truly new or just reconnected
                    mac_lower = mac.lower()
                    is_truly_new = mac_lower not in self._known_macs
                    if is_truly_new:
                        self._known_macs.add(mac_lower)
                        self._known_store.async_delay_save(
                            lambda: sorted(self._known_macs), 10
                        )
                    event_type = (
                        "new_device_connected" if is_truly_new else "device_connected"
                    )

                    self._trigger_event(
                        event_type,
                        {
                            "mac": mac,
                            "hostname": device_info.hostname or "unknown",
                            "ip": device_info.ip or "unknown",
                            "is_wireless": device_info.is_wireless,
                            "connection_type": device_info.connection_type,
                            "interface": device_info.interface,
                        },
                    )
                    # Write state per event so multiple events in one poll aren't overwritten.
                    self.async_write_ha_state()
                    _LOGGER.debug(
                        "%s event: %s (%s) connected",
                        event_type.replace("_", " ").title(),
                        device_info.hostname,
                        mac,
                    )

            # Update last seen timestamp
            self._connected_macs[mac] = current_time

        # Disconnections (with 60s grace period to handle polling glitches)
        disconnection_threshold = 60
        gone_macs = [
            mac
            for mac, last_seen in self._connected_macs.items()
            if mac not in current_connected
            and (current_time - last_seen) > disconnection_threshold
        ]

        for mac in gone_macs:
            self._trigger_event(
                "device_disconnected",
                {"mac": mac},
            )
            self.async_write_ha_state()
            _LOGGER.debug("Device disconnected event: %s", mac)
            del self._connected_macs[mac]

        super()._handle_coordinator_update()
