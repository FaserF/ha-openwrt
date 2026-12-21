"""Temperature sensor for extra OpenWrt thermal zones."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, EntityCategory, UnitOfTemperature
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from ..const import DOMAIN
from ..coordinator import OpenWrtDataCoordinator


class OpenWrtTemperatureSensor(CoordinatorEntity[OpenWrtDataCoordinator], SensorEntity):
    """Temperature sensor for extra thermal zones."""

    _attr_has_entity_name = True
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False

    def __init__(
        self, coordinator: OpenWrtDataCoordinator, entry: ConfigEntry, zone_name: str
    ) -> None:
        """Initialize."""
        super().__init__(coordinator)
        self._zone_name = zone_name
        self._attr_unique_id = (
            f"{entry.entry_id}_temp_{zone_name.lower().replace(' ', '_')}"
        )
        self._attr_name = f"Temperature {zone_name}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id or entry.data[CONF_HOST])},
        )

    @property
    def native_value(self) -> float | None:
        """Return value."""
        if not self.coordinator.data:
            return None
        return self.coordinator.data.system_resources.temperatures.get(self._zone_name)
