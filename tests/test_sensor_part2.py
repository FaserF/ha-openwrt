"""Test the OpenWrt sensor platform."""

from unittest.mock import MagicMock, patch

import pytest
from homeassistant.components.sensor import SensorDeviceClass

from custom_components.openwrt.api.base import (
    ConnectedDevice,
    OpenWrtData,
    SystemResources,
    WirelessInterface,
)
from custom_components.openwrt.sensor import _get_system_sensors
from custom_components.openwrt.sensors.wireless import _create_wifi_base_sensors


async def test_wifi_sensor_cleanup_preserves_sensors_matching_ifname_or_radio() -> None:
    """Test that wireless sensors keyed with ifname or radio are not deleted as orphans (#151)."""
    from custom_components.openwrt.api.base import WirelessInterface
    from custom_components.openwrt.sensor import async_setup_entry

    hass = MagicMock()
    entry = MagicMock()
    entry.entry_id = "test_entry"
    entry.data = {}
    entry.options = {}

    coordinator = MagicMock()
    coordinator.data = OpenWrtData(
        wireless_interfaces=[
            WirelessInterface(
                name="phy0-ap0",
                section="default_radio0",
                ifname="phy0-ap0",
                radio="radio0",
                ssid="MySSID",
            )
        ]
    )
    coordinator.async_add_listener = MagicMock(return_value=MagicMock())

    hass.data = {"openwrt": {entry.entry_id: {"coordinator": coordinator}}}

    mock_ent_reg = MagicMock()
    ent1 = MagicMock(
        domain="sensor",
        entity_id="sensor.radio0_clients",
        unique_id="test_entry_wifi_radio0_clients",
    )
    ent2 = MagicMock(
        domain="sensor",
        entity_id="sensor.phy0_ap0_clients",
        unique_id="test_entry_wifi_phy0-ap0_clients",
    )
    ent3 = MagicMock(
        domain="sensor",
        entity_id="sensor.myssid_clients",
        unique_id="test_entry_wifi_MySSID_clients",
    )
    orphan = MagicMock(
        domain="sensor",
        entity_id="sensor.ghost_clients",
        unique_id="test_entry_wifi_ghost_clients",
    )

    job_callbacks = []
    hass.add_job = lambda cb: job_callbacks.append(cb)

    with (
        patch(
            "custom_components.openwrt.sensor.er.async_get",
            return_value=mock_ent_reg,
        ),
        patch(
            "custom_components.openwrt.sensor.er.async_entries_for_config_entry",
            return_value=[ent1, ent2, ent3, orphan],
        ),
    ):
        await async_setup_entry(hass, entry, MagicMock())
        for cb in job_callbacks:
            cb()

    # ent1, ent2 and ent3 must NOT be removed; orphan must be removed
    mock_ent_reg.async_remove.assert_called_once_with("sensor.ghost_clients")


async def test_wifi_sensor_individual_self_healing_recovery() -> None:
    """Test that missing individual sensors are recreated even if key was tracked."""
    from custom_components.openwrt.sensors.wireless import _async_setup_wireless_sensors

    hass = MagicMock()
    entry = MagicMock()
    entry.entry_id = "test_entry"

    mock_ent_reg = MagicMock()
    # Simulate that clients sensor exists in registry, but channel sensor is missing
    mock_ent_reg.async_get_entity_id.side_effect = lambda domain, domain_name, uid: (
        "sensor.existing_clients" if uid.endswith("_clients") else None
    )

    coordinator = MagicMock()
    coordinator.hass = hass
    coordinator.data = OpenWrtData(
        wireless_interfaces=[
            WirelessInterface(
                name="wlan0",
                section="cfg0",
                ssid="TestSSID",
                mode="ap",
            )
        ]
    )

    entities = []
    # tracked_keys already has the clients uid
    tracked_keys = {"test_entry_wifi_cfg0_clients"}

    with patch(
        "custom_components.openwrt.sensors.wireless.er.async_get",
        return_value=mock_ent_reg,
    ):
        _async_setup_wireless_sensors(coordinator, entry, entities, tracked_keys)

    # Missing sensors (e.g., channel) should be added, but existing clients sensor should NOT be duplicated
    added_uids = [e.unique_id for e in entities]
    assert "test_entry_wifi_cfg0_clients" not in added_uids
    assert "test_entry_wifi_cfg0_channel" in added_uids
    assert "test_entry_wifi_cfg0_channel" in tracked_keys


def test_wireless_client_count_fallback() -> None:
    """Test that wireless clients sensor falls back to interface clients_count."""
    from custom_components.openwrt.sensors.wireless import _create_wifi_base_sensors

    wifi_iface = WirelessInterface(
        name="phy1-ap0",
        section="cfg03a",
        ifname="wlan1",
        ssid="MyWiFi",
        clients_count=5,
    )
    data = OpenWrtData(
        wireless_interfaces=[wifi_iface],
        connected_devices=[],
    )

    mock_coordinator = MagicMock()
    mock_coordinator.data = data
    mock_entry = MagicMock()
    mock_entry.entry_id = "test_entry"

    entities: list = []
    _create_wifi_base_sensors(
        mock_coordinator,
        mock_entry,
        "phy1-ap0",
        "MyWiFi",
        "5 GHz",
        "cfg03a",
        "wlan1",
        entities,
    )
    clients_sensor = next(
        s for s in entities if s.entity_description.key == "wifi_cfg03a_clients"
    )
    assert clients_sensor.native_value == 5

    # Check system level wireless clients fallback
    sys_sensors = _get_system_sensors()
    system_wireless_clients = next(
        s for s in sys_sensors if s.key == "wireless_clients"
    )
    assert system_wireless_clients.value_fn(data) == 5


def test_wifi_clients_sensor_stable_id_matching() -> None:
    """Test that wifi client count matches devices via stable_id mapping."""
    wifi_iface = WirelessInterface(
        name="wifinet0",
        section="default_radio0",
        ifname="",
        ssid="MyHomeWiFi",
    )
    device = ConnectedDevice(
        mac="11:22:33:44:55:66",
        interface="phy0-ap0",
        is_wireless=True,
        connected=True,
    )
    data = OpenWrtData(
        wireless_interfaces=[wifi_iface],
        connected_devices=[device],
        all_connected_devices=[device],
    )

    mock_coordinator = MagicMock()
    mock_coordinator.data = data
    mock_coordinator.interface_to_stable_id = {
        "phy0-ap0": "MyHomeWiFi_2.4 GHz",
        "wifinet0": "MyHomeWiFi_2.4 GHz",
        "default_radio0": "MyHomeWiFi_2.4 GHz",
    }
    mock_entry = MagicMock()
    mock_entry.entry_id = "test_entry"

    entities: list = []
    _create_wifi_base_sensors(
        mock_coordinator,
        mock_entry,
        "wifinet0",
        "MyHomeWiFi",
        "2.4 GHz",
        "default_radio0",
        "",
        entities,
    )
    clients_sensor = next(
        s for s in entities if s.entity_description.key == "wifi_default_radio0_clients"
    )
    assert clients_sensor.native_value == 1

    sys_sensors = _get_system_sensors()
    connected_clients = next(s for s in sys_sensors if s.key == "connected_clients")
    assert connected_clients.value_fn(data) == 1
    attrs = connected_clients.attrs_fn(data)
    assert attrs["wireless"] == 1
    assert attrs["wired"] == 0


def test_wireless_clients_reach_zero_when_disconnected() -> None:
    """Test that wireless clients and wifi interface sensor reach 0 when devices disconnect (#213)."""
    wifi_iface = WirelessInterface(
        name="wifinet0",
        section="default_radio0",
        ifname="",
        ssid="MyHomeWiFi",
        clients_count=0,
    )
    device = ConnectedDevice(
        mac="11:22:33:44:55:66",
        interface="phy0-ap0",
        is_wireless=True,
        connected=False,
    )
    data = OpenWrtData(
        wireless_interfaces=[wifi_iface],
        connected_devices=[device],
        all_connected_devices=[device],
    )

    mock_coordinator = MagicMock()
    mock_coordinator.data = data
    mock_coordinator.interface_to_stable_id = {
        "phy0-ap0": "MyHomeWiFi_2.4 GHz",
        "wifinet0": "MyHomeWiFi_2.4 GHz",
        "default_radio0": "MyHomeWiFi_2.4 GHz",
    }
    mock_entry = MagicMock()
    mock_entry.entry_id = "test_entry"

    entities: list = []
    _create_wifi_base_sensors(
        mock_coordinator,
        mock_entry,
        "wifinet0",
        "MyHomeWiFi",
        "2.4 GHz",
        "default_radio0",
        "",
        entities,
    )
    clients_sensor = next(
        s for s in entities if s.entity_description.key == "wifi_default_radio0_clients"
    )
    assert clients_sensor.native_value == 0

    sys_sensors = _get_system_sensors()
    connected_clients = next(s for s in sys_sensors if s.key == "connected_clients")
    assert connected_clients.value_fn(data) == 0
    attrs = connected_clients.attrs_fn(data)
    assert attrs["wireless"] == 0

    wireless_clients = next(s for s in sys_sensors if s.key == "wireless_clients")
    assert wireless_clients.value_fn(data) == 0


def test_wifi_bitrate_and_network_units() -> None:
    """Verify standardized Wi-Fi bitrate and network rate/data units (#225, #238)."""
    from homeassistant.const import UnitOfDataRate, UnitOfInformation

    from custom_components.openwrt.api.base import NetworkInterface
    from custom_components.openwrt.coordinator import OpenWrtDataCoordinator
    from custom_components.openwrt.sensor import _create_net_sensors
    from custom_components.openwrt.sensors.wireless import _create_wifi_sensors

    coordinator = MagicMock()
    coordinator.router_id = "router_mac"
    coordinator.interface_to_stable_id = {"wlan1": "Main_5 GHz"}
    coordinator.last_update_success = True
    iface = NetworkInterface(
        name="wan",
        protocol="dhcp",
        rx_bytes=10_000_000,
        tx_bytes=5_000_000,
    )
    coordinator._prev_network_stats = {
        "wan": {"rx_bytes": 0, "tx_bytes": 0, "time": 100.0}
    }
    coordinator._last_update_time = 100.0
    coordinator.data = OpenWrtData(
        network_interfaces=[iface],
        wireless_interfaces=[
            WirelessInterface(
                name="wlan1",
                ssid="Main",
                mode="sta",
                radio="radio1",
                band="5 GHz",
            )
        ],
    )
    entry = MagicMock(entry_id="test_entry", unique_id="router_mac")
    entry.options = {}

    OpenWrtDataCoordinator._async_process_network_rates(
        coordinator, coordinator.data, 110.0
    )
    assert iface.rx_rate == 8.0
    assert iface.tx_rate == 4.0

    net_sensors = _create_net_sensors(coordinator, entry, iface)
    rx_rate = next(
        s for s in net_sensors if s.entity_description.key == "net_wan_rx_rate"
    )
    rx_total = next(s for s in net_sensors if s.entity_description.key == "net_wan_rx")
    assert rx_rate.entity_description.device_class == SensorDeviceClass.DATA_RATE
    assert (
        rx_rate.entity_description.native_unit_of_measurement
        == UnitOfDataRate.MEGABITS_PER_SECOND
    )
    assert (
        rx_total.entity_description.native_unit_of_measurement
        == UnitOfInformation.MEBIBYTES
    )

    wifi_sensors = _create_wifi_sensors(coordinator, entry, "wlan1", "Main", "sta")
    bitrate = next(
        s for s in wifi_sensors if s.entity_description.key == "wifi_wlan1_bitrate"
    )
    assert bitrate.entity_description.device_class == SensorDeviceClass.DATA_RATE
    assert (
        bitrate.entity_description.native_unit_of_measurement
        == UnitOfDataRate.MEGABITS_PER_SECOND
    )


def test_temperature_sensor_waits_for_a_reading() -> None:
    """Test that boards without a thermal sensor get no temperature sensor."""
    from custom_components.openwrt.sensors.system import _async_setup_system_sensors

    entry = MagicMock()
    entry.entry_id = "test_entry"
    coordinator = MagicMock()
    coordinator.data = OpenWrtData(system_resources=SystemResources(temperature=None))
    tracked_keys: set[str] = set()

    def _keys() -> list[str]:
        entities: list = []
        _async_setup_system_sensors(
            coordinator, entry, entities, MagicMock(), tracked_keys
        )
        return [e.entity_description.key for e in entities]

    assert "temperature" not in _keys()

    # Discovery reruns on every update, so a later reading adds it once
    coordinator.data.system_resources.temperature = 61.4
    assert _keys().count("temperature") == 1
    assert "temperature" not in _keys()


@pytest.mark.parametrize(("temperature", "removed"), [(None, True), (61.4, False)])
async def test_temperature_sensor_cleanup_without_a_reading(
    temperature: float | None, removed: bool
) -> None:
    """Test that an existing temperature sensor is removed when none is read."""
    from custom_components.openwrt.sensor import async_setup_entry

    hass = MagicMock()
    entry = MagicMock()
    entry.entry_id = "test_entry"
    entry.data = {}
    entry.options = {}
    coordinator = MagicMock()
    coordinator.data = OpenWrtData(
        system_resources=SystemResources(temperature=temperature)
    )
    hass.data = {"openwrt": {entry.entry_id: {"coordinator": coordinator}}}
    jobs: list = []
    hass.add_job = jobs.append
    ent_reg = MagicMock()
    temp = MagicMock(
        domain="sensor",
        entity_id="sensor.router_temperature",
        unique_id="test_entry_temperature",
    )

    with (
        patch("custom_components.openwrt.sensor.er.async_get", return_value=ent_reg),
        patch(
            "custom_components.openwrt.sensor.er.async_entries_for_config_entry",
            return_value=[temp],
        ),
    ):
        await async_setup_entry(hass, entry, MagicMock())
        for job in jobs:
            job()

    assert ent_reg.async_remove.called is removed
