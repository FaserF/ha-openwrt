"""VPN interface sensors for OpenWrt."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfInformation

from ..const import CONF_ENABLE_VPN
from ..coordinator import OpenWrtDataCoordinator
from .base import (
    OpenWrtSensorDescription,
    OpenWrtSensorEntity,
    _bytes_to_mb,
)


def _create_vpn_sensors(
    coordinator: OpenWrtDataCoordinator,
    entry: ConfigEntry,
    iface_name: str,
    vpn_type: str,
) -> list[OpenWrtSensorEntity]:
    """Create sensors for a VPN interface."""
    label = f"VPN {iface_name}"
    sensors: list[OpenWrtSensorEntity] = []

    sensors.append(
        OpenWrtSensorEntity(
            coordinator,
            entry,
            OpenWrtSensorDescription(
                key=f"vpn_{iface_name}_rx",
                name=f"{label} RX",
                translation_key="vpn_rx",
                translation_placeholders={"interface": iface_name},
                native_unit_of_measurement=UnitOfInformation.MEBIBYTES,
                device_class=SensorDeviceClass.DATA_SIZE,
                state_class=SensorStateClass.TOTAL_INCREASING,
                entity_category=EntityCategory.DIAGNOSTIC,
                entity_registry_enabled_default=entry.options.get(
                    CONF_ENABLE_VPN, True
                ),
                value_fn=lambda data, n=iface_name: next(
                    (
                        _bytes_to_mb(v.rx_bytes)
                        for v in data.vpn_interfaces
                        if v.name == n
                    ),
                    0,
                ),
            ),
        )
    )

    sensors.append(
        OpenWrtSensorEntity(
            coordinator,
            entry,
            OpenWrtSensorDescription(
                key=f"vpn_{iface_name}_tx",
                name=f"{label} TX",
                translation_key="vpn_tx",
                translation_placeholders={"interface": iface_name},
                native_unit_of_measurement=UnitOfInformation.MEBIBYTES,
                device_class=SensorDeviceClass.DATA_SIZE,
                state_class=SensorStateClass.TOTAL_INCREASING,
                entity_category=EntityCategory.DIAGNOSTIC,
                entity_registry_enabled_default=entry.options.get(
                    CONF_ENABLE_VPN, True
                ),
                value_fn=lambda data, n=iface_name: next(
                    (
                        _bytes_to_mb(v.tx_bytes)
                        for v in data.vpn_interfaces
                        if v.name == n
                    ),
                    0,
                ),
            ),
        )
    )

    if vpn_type == "wireguard":
        sensors.append(
            OpenWrtSensorEntity(
                coordinator,
                entry,
                OpenWrtSensorDescription(
                    key=f"vpn_{iface_name}_peers",
                    name=f"{label} Peers",
                    translation_key="vpn_peers",
                    state_class=SensorStateClass.MEASUREMENT,
                    entity_registry_enabled_default=entry.options.get(
                        CONF_ENABLE_VPN, True
                    ),
                    value_fn=lambda data, n=iface_name: next(
                        (v.peers for v in data.vpn_interfaces if v.name == n),
                        0,
                    ),
                    attrs_fn=lambda data, n=iface_name: next(
                        (
                            {"latest_handshake": v.latest_handshake, "type": v.type}
                            for v in data.vpn_interfaces
                            if v.name == n
                        ),
                        {},
                    ),
                ),
            ),
        )

    return sensors
