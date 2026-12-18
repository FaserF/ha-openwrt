"""Number platform for OpenWrt integration.

Exposes configurable numeric parameters as number entities,
allowing direct dashboard control instead of requiring the options flow.
"""

from __future__ import annotations

import logging
import shlex
from typing import Any, cast

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import ChildDeviceInfo, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DATA_CLIENT, DATA_COORDINATOR, DOMAIN
from .coordinator import OpenWrtDataCoordinator
from .helpers import (
    _get_router_device_id,
    format_radio_device_id,
    format_radio_name,
    format_subdevice_name,
    resolve_router_name,
)

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up OpenWrt number entities from a config entry."""
    coordinator: OpenWrtDataCoordinator = hass.data[DOMAIN][entry.entry_id][
        DATA_COORDINATOR
    ]

    tracked_keys: set[str] = set()

    def _async_add_new_entities() -> None:
        """Add new entities when devices are discovered."""
        if not coordinator.data:
            return

        new_entities: list[NumberEntity] = []
        perms = coordinator.data.permissions
        pkgs = coordinator.data.packages

        # TX Power is configured on the physical radio, not on an SSID interface.
        if perms.write_wireless:
            for wifi in coordinator.data.wireless_interfaces:
                if wifi.radio:
                    key = f"txpower_{wifi.radio}"
                    if key not in tracked_keys:
                        tracked_keys.add(key)
                        new_entities.append(
                            OpenWrtTxPowerNumber(
                                coordinator,
                                entry,
                                wifi.radio,
                                wifi.band,
                            ),
                        )

        # SQM Limits
        if perms.write_sqm and pkgs.sqm_scripts is not False:
            for sqm in coordinator.data.sqm:
                if sqm.section_id:
                    for direction in ("download", "upload"):
                        key = f"sqm_{sqm.section_id}_{direction}"
                        if key not in tracked_keys:
                            tracked_keys.add(key)
                            if direction == "download":
                                new_entities.append(
                                    OpenWrtSqmDownloadNumber(
                                        coordinator,
                                        entry,
                                        sqm.section_id,
                                        sqm.name,
                                    ),
                                )
                            else:
                                new_entities.append(
                                    OpenWrtSqmUploadNumber(
                                        coordinator,
                                        entry,
                                        sqm.section_id,
                                        sqm.name,
                                    ),
                                )

        if new_entities:
            async_add_entities(new_entities)

        # Remove TX-power entities for radios that are no longer present in the data.
        # A zero reading means OpenWrt did not provide a usable value; the entity
        # should remain in the registry and become unavailable instead of being removed.
        current_radios = {
            wifi.radio for wifi in coordinator.data.wireless_interfaces if wifi.radio
        }
        entity_registry = er.async_get(hass)
        for entity in er.async_entries_for_config_entry(
            entity_registry, entry.entry_id
        ):
            if entity.domain == "number" and "_txpower_" in entity.unique_id:
                radio = entity.unique_id.split("_txpower_")[-1]
                if radio not in current_radios:
                    entity_registry.async_remove(entity.entity_id)
                    tracked_keys.discard(f"txpower_{radio}")

        # Keep tracked_keys in sync with the radios currently present in the data
        # without discarding non-radio keys such as sqm_*.
        stale_txpower_keys = {
            k
            for k in tracked_keys
            if k.startswith("txpower_") and k[len("txpower_") :] not in current_radios
        }
        tracked_keys.difference_update(stale_txpower_keys)

    # Register listener and run initial discovery
    entry.async_on_unload(coordinator.async_add_listener(_async_add_new_entities))
    _async_add_new_entities()


class OpenWrtTxPowerNumber(CoordinatorEntity[OpenWrtDataCoordinator], NumberEntity):
    """Number entity for WiFi TX Power control."""

    _attr_has_entity_name = True
    _attr_mode = NumberMode.SLIDER
    _attr_native_min_value = 1
    _attr_native_max_value = 30
    _attr_native_step = 1
    _attr_native_unit_of_measurement = "dBm"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = "wifi_txpower_control"

    def __init__(
        self,
        coordinator: OpenWrtDataCoordinator,
        entry: ConfigEntry,
        radio: str,
        band: str,
    ) -> None:
        """Initialize the TX Power number entity."""
        super().__init__(coordinator)
        self._radio = radio
        self._entry = entry
        router_name = resolve_router_name(
            entry, coordinator.data.device_info if coordinator.data else None
        )
        label = format_subdevice_name(
            format_radio_name(radio, band), entry, router_name
        )
        self._attr_name = "Transmit power"
        self._attr_unique_id = f"{entry.entry_id}_txpower_{radio}"
        parent_id = _get_router_device_id(coordinator.hass, coordinator, entry)
        radio_identifiers = {
            (DOMAIN, format_radio_device_id(coordinator.router_id, radio))
        }
        self._attr_device_info = (
            ChildDeviceInfo(
                identifiers=radio_identifiers,
                name=label,
                parent_device_id=parent_id,
            )
            if parent_id is not None
            else DeviceInfo(
                identifiers=radio_identifiers,
                name=label,
            )
        )

    @property
    def native_max_value(self) -> float:
        """Return the maximum supported TX power limit."""
        if self.coordinator.data:
            for wifi in self.coordinator.data.wireless_interfaces:
                if wifi.radio == self._radio:
                    if wifi.txpower_offset and wifi.txpower_offset > 0:
                        return float(wifi.txpower_offset)
                    if wifi.txpower > 30:
                        return float(wifi.txpower)
        return 30.0

    @property
    def native_value(self) -> float | None:
        """Return the current TX power."""
        if self.coordinator.data:
            for wifi in self.coordinator.data.wireless_interfaces:
                if wifi.radio == self._radio and wifi.txpower > 0:
                    return wifi.txpower
        return None

    async def async_set_native_value(self, value: float) -> None:
        """Set the TX power via UCI."""
        client = self.hass.data[DOMAIN][self._entry.entry_id][DATA_CLIENT]
        txpower = int(value)

        try:
            await client.execute_command(
                f"uci set {shlex.quote(f'wireless.{self._radio}.txpower={txpower}')} && "
                f"uci commit wireless && wifi reload",
            )
        except Exception as err:
            _LOGGER.exception(
                "Failed to set TX power for %s: %s",
                self._radio,
                err,
            )
            raise

        await self.coordinator.async_request_refresh()


class OpenWrtSqmNumber(CoordinatorEntity[OpenWrtDataCoordinator], NumberEntity):
    """Base class for SQM number entities."""

    _attr_has_entity_name = True
    _attr_mode = NumberMode.BOX
    _attr_native_min_value = 0
    _attr_native_max_value = 1000000  # 1 Gbit/s
    _attr_native_step = 100
    _attr_native_unit_of_measurement = "kbit/s"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        coordinator: OpenWrtDataCoordinator,
        entry: ConfigEntry,
        section_id: str,
        name: str,
    ) -> None:
        """Initialize the SQM number entity."""
        super().__init__(coordinator)
        self._section_id = section_id
        self._entry = entry
        self._sqm_name = name
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, cast(str, entry.unique_id or entry.data[CONF_HOST]))},
        )

    @property
    def native_value(self) -> float | None:
        """Return the current value."""
        if self.coordinator.data:
            for sqm in self.coordinator.data.sqm:
                if sqm.section_id == self._section_id:
                    return self._get_sqm_value(sqm)
        return None

    def _get_sqm_value(self, sqm: Any) -> int:
        """Get the specific SQM value (download or upload)."""
        raise NotImplementedError

    async def async_set_native_value(self, value: float) -> None:
        """Set the SQM limit via UCI."""
        client = self.hass.data[DOMAIN][self._entry.entry_id][DATA_CLIENT]
        try:
            await client.set_sqm_config(
                self._section_id,
                **{self._option_key: int(value)},
            )
        except Exception as err:
            _LOGGER.exception(
                "Failed to set SQM %s for %s: %s",
                self._option_key,
                self._sqm_name,
                err,
            )
            raise
        await self.coordinator.async_request_refresh()

    @property
    def _option_key(self) -> str:
        """UCI option key."""
        raise NotImplementedError


class OpenWrtSqmDownloadNumber(OpenWrtSqmNumber):
    """Number entity for SQM download limit."""

    _attr_translation_key = "sqm_download"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Initialize."""
        super().__init__(*args, **kwargs)
        self._attr_name = f"SQM {self._sqm_name} Download Limit"
        self._attr_unique_id = f"{self._entry.entry_id}_sqm_{self._section_id}_download"

    def _get_sqm_value(self, sqm: Any) -> int:
        return sqm.download

    @property
    def _option_key(self) -> str:
        return "download"


class OpenWrtSqmUploadNumber(OpenWrtSqmNumber):
    """Number entity for SQM upload limit."""

    _attr_translation_key = "sqm_upload"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Initialize."""
        super().__init__(*args, **kwargs)
        self._attr_name = f"SQM {self._sqm_name} Upload Limit"
        self._attr_unique_id = f"{self._entry.entry_id}_sqm_{self._section_id}_upload"

    def _get_sqm_value(self, sqm: Any) -> int:
        return sqm.upload

    @property
    def _option_key(self) -> str:
        return "upload"
