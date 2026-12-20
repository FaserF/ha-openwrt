"""Test the OpenWrt sensor platform."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.components.sensor import SensorDeviceClass

from custom_components.openwrt.api.base import (
    ConnectedDevice,
    OpenWrtData,
    SystemResources,
    WirelessInterface,
)
from custom_components.openwrt.sensor import OpenWrtSensorEntity, _get_system_sensors
from custom_components.openwrt.sensors.wireless import _create_wifi_base_sensors


def test_uptime_conversion() -> None:
    """Test that uptime uses timestamp for HA formatting."""
    now = datetime(2024, 1, 1, 12, 0, 0, tzinfo=UTC)
    data = OpenWrtData(
        system_resources=SystemResources(
            uptime=120,
            memory_total=1000,
            memory_used=500,
            load_1min=0.1,
        ),
        connected_devices=[],
        network_interfaces=[],
        wireless_interfaces=[],
        boot_time=now - timedelta(seconds=120),
    )

    coordinator = MagicMock()
    coordinator.data = data
    entry = MagicMock()
    entry.entry_id = "test"

    # Find uptime description
    uptime_desc = next(d for d in _get_system_sensors() if d.key == "uptime")

    # Check description
    assert uptime_desc.device_class == SensorDeviceClass.TIMESTAMP

    # Check value via entity
    with patch("custom_components.openwrt.sensor.dt_util.utcnow", return_value=now):
        sensor = OpenWrtSensorEntity(coordinator, entry, uptime_desc)
        assert sensor.native_value == now - timedelta(seconds=120)


def test_sensor_english_names() -> None:
    """Test that system sensors have explicit English names."""
    # Check some key sensors in _get_system_sensors()
    system_sensors = _get_system_sensors()
    memory_usage = next(d for d in system_sensors if d.key == "memory_usage")
    assert memory_usage.name == "Memory Usage"

    load_sensor = next(d for d in system_sensors if d.key == "load_1min")
    assert load_sensor.name == "System Load (1m)"

    uptime_sensor = next(d for d in system_sensors if d.key == "uptime")
    assert uptime_sensor.name == "Uptime"


def test_wifi_sensor_ap_mode_suppression() -> None:
    """Test that signal sensors are suppressed for AP mode interfaces."""
    from custom_components.openwrt.sensor import _create_wifi_sensors

    coordinator = MagicMock()
    entry = MagicMock()
    entry.entry_id = "test"

    # Test AP mode
    sensors_ap = _create_wifi_sensors(coordinator, entry, "wlan0", "TestSSID", "ap")
    # Should only have Clients, Channel, TX Power, HT Mode, Hardware Mode
    # Signal, Quality, Bitrate, Noise should be missing
    keys_ap = [s.entity_description.key for s in sensors_ap]
    assert "wifi_wlan0_clients" in keys_ap
    assert "wifi_wlan0_channel" in keys_ap
    assert "wifi_wlan0_signal" not in keys_ap
    assert "wifi_wlan0_quality" not in keys_ap
    assert "wifi_wlan0_bitrate" not in keys_ap

    # Test STA mode
    sensors_sta = _create_wifi_sensors(coordinator, entry, "wlan1", "TestSSID", "sta")
    keys_sta = [s.entity_description.key for s in sensors_sta]
    assert "wifi_wlan1_clients" in keys_sta
    assert "wifi_wlan1_signal" in keys_sta
    assert "wifi_wlan1_quality" in keys_sta
    assert "wifi_wlan1_bitrate" in keys_sta


def test_wifi_sensors_are_grouped_under_their_ssid_below_the_radio() -> None:
    """Put SSID metrics on an SSID device nested below its physical radio."""
    from custom_components.openwrt.sensor import _create_wifi_sensors

    coordinator = MagicMock()
    coordinator.router_id = "router_mac"
    coordinator.interface_to_stable_id = {"phy0-ap0": "Main_2.4 GHz"}
    coordinator.data = OpenWrtData(
        wireless_interfaces=[
            WirelessInterface(
                name="phy0-ap0",
                ssid="Main",
                radio="radio0",
                band="2.4 GHz",
            )
        ]
    )
    entry = MagicMock(entry_id="test", unique_id="router_mac")

    radio_dev = MagicMock(id="radio0_dev_id")
    registry = MagicMock()
    registry.async_get_device.return_value = radio_dev

    with (
        patch("homeassistant.helpers.device_registry.async_get", return_value=registry),
        patch("custom_components.openwrt.sensor.DeviceInfo", side_effect=dict),
    ):
        sensors = _create_wifi_sensors(
            coordinator,
            entry,
            "phy0-ap0",
            "Main",
            "ap",
            "2.4 GHz",
        )

    assert sensors
    assert {
        next(iter(sensor._attr_device_info["identifiers"])) for sensor in sensors
    } == {("openwrt", "router_mac_ap_Main_2.4 GHz")}
    assert {sensor._attr_device_info["name"] for sensor in sensors} == {
        "SSID Main (2.4 GHz)"
    }
    assert {sensor._attr_device_info["parent_device_id"] for sensor in sensors} == {
        "radio0_dev_id"
    }


def test_device_sensor_case_insensitivity() -> None:
    """Test that device diagnostic sensors correctly match MAC addresses case-insensitively."""
    from custom_components.openwrt.api.base import ConnectedDevice
    from custom_components.openwrt.sensor import _create_device_sensors

    # Device has lowercased MAC
    device = ConnectedDevice(
        mac="aa:bb:cc:dd:ee:ff",
        is_wireless=True,
        rx_rate=120100,
        tx_rate=86600,
        signal=-50,
        noise=-95,
    )

    coordinator = MagicMock()
    # Data has device with uppercase MAC
    coordinator.data = OpenWrtData(
        connected_devices=[
            ConnectedDevice(
                mac="AA:BB:CC:DD:EE:FF",
                is_wireless=True,
                rx_rate=120100,
                tx_rate=86600,
                signal=-50,
                noise=-95,
            )
        ]
    )
    # Mock coordinator update status
    coordinator.last_update_success = True
    entry = MagicMock()
    entry.entry_id = "test"

    sensors = _create_device_sensors(coordinator, entry, device)

    # We should have 4 sensors (signal, rx_rate, tx_rate, noise)
    assert len(sensors) == 4

    # Check that they are available and return the correct value despite case difference
    for sensor in sensors:
        assert sensor.available is True
        if "signal" in sensor.entity_description.key:
            assert sensor.native_value == -50
        elif "rx_rate" in sensor.entity_description.key:
            assert sensor.native_value == 120.1
        elif "tx_rate" in sensor.entity_description.key:
            assert sensor.native_value == 86.6
        elif "noise" in sensor.entity_description.key:
            assert sensor.native_value == -95


def test_assoc_rate_robustness() -> None:
    """Test that _get_assoc_rate successfully parses multiple nested formats from iwinfo and hostapd."""
    from custom_components.openwrt.api.base import OpenWrtClient

    # 1. Hostapd nested "rate" dict (in Kbps)
    assert OpenWrtClient._get_assoc_rate(None, {"rate": {"rx": 866700}}, "rx") == 866700

    # 2. Iwinfo direction dict containing "rate" (in Kbps)
    assert OpenWrtClient._get_assoc_rate(None, {"rx": {"rate": 120100}}, "rx") == 120100

    # 3. Hostapd legacy/tenths-of-Mbps "rx_rate" or "tx_rate" containing "rate" dict (converted to Kbps)
    assert (
        OpenWrtClient._get_assoc_rate(None, {"rx_rate": {"rate": 8660}}, "rx") == 866000
    )

    # 4. Hostapd legacy/tenths-of-Mbps "rx_rate" as int (converted to Kbps)
    assert OpenWrtClient._get_assoc_rate(None, {"rx_rate": 8660}, "rx") == 866000

    # 5. Fallback/Direct number
    assert OpenWrtClient._get_assoc_rate(None, {"rx": 120100}, "rx") == 120100


def test_wifi_sensor_section_and_ifname_matching() -> None:
    """Test that wifi sensors match values using section or ifname when name differs."""
    from custom_components.openwrt.api.base import WirelessInterface
    from custom_components.openwrt.sensor import _create_wifi_sensors

    coordinator = MagicMock()
    entry = MagicMock()
    entry.entry_id = "test"

    wifi_iface = WirelessInterface(
        name="phy0-ap0",
        section="default_radio0",
        ifname="phy0-ap0",
        ssid="MyNet",
        mode="ap",
        channel=1,
        txpower=18,
    )
    coordinator.data = OpenWrtData(wireless_interfaces=[wifi_iface])

    # Create wifi sensors initialized with iface_name="default_radio0" and section_id="default_radio0"
    sensors = _create_wifi_sensors(
        coordinator,
        entry,
        iface_name="default_radio0",
        ssid="MyNet",
        mode="ap",
        frequency="2.4 GHz",
        section_id="default_radio0",
        ifname="phy0-ap0",
    )

    # Verify txpower diagnostic sensor reads txpower correctly via section fallback
    tx_sensor = next(s for s in sensors if "txpower" in s.entity_description.key)
    assert tx_sensor.native_value == 18

    # Verify channel sensor reads channel correctly via section fallback
    channel_sensor = next(s for s in sensors if "channel" in s.entity_description.key)
    assert channel_sensor.native_value == 1


def test_net_ipv4_sensor_availability() -> None:
    """Test that IPv4 and IPv6 address sensors are only created when an IP is present."""
    from custom_components.openwrt.api.base import NetworkInterface
    from custom_components.openwrt.sensor import (
        _create_net_address_sensors,
        _create_net_sensors,
    )

    coordinator = MagicMock()
    entry = MagicMock()
    entry.entry_id = "test"

    iface_with_ip = NetworkInterface(
        name="lan",
        protocol="static",
        ipv4_address="192.168.1.1",
        ipv6_address="2001:db8::1",
        dns_servers=["2001:4860:4860::8888"],
        ipv6_prefix=["2001:db8:abcd::/56"],
        ipv6_prefix_assignment=[
            {
                "address": "2001:db8::",
                "mask": 64,
                "preferred": 50705,
                "valid": 50705,
                "local-address": {
                    "address": "2001:db8::1",
                    "mask": 64,
                },
            },
            {
                "address": "fd12:3456:789a::",
                "mask": 64,
                "local-address": {
                    "address": "fd12:3456:789a::1",
                    "mask": 64,
                },
            },
        ],
    )
    iface_no_ip_proto = NetworkInterface(
        name="wwan", protocol="dhcp", ipv4_address="", ipv6_address=""
    )
    iface_physical_only = NetworkInterface(
        name="lan1", protocol="", ipv4_address="", ipv6_address=""
    )

    coordinator.data = OpenWrtData(
        network_interfaces=[iface_with_ip, iface_no_ip_proto, iface_physical_only]
    )
    coordinator.last_update_success = True

    interface_sensors = _create_net_sensors(coordinator, entry, iface_with_ip)
    assert not any(
        sensor.entity_description.key in {"net_lan_ipv4", "net_lan_ipv6"}
        for sensor in interface_sensors
    )

    address_sensors_with_ip = []
    _create_net_address_sensors(
        coordinator, entry, iface_with_ip, address_sensors_with_ip
    )
    ipv4_sensor_with_ip = next(
        s for s in address_sensors_with_ip if s.entity_description.key == "net_lan_ipv4"
    )
    assert ipv4_sensor_with_ip.entity_registry_enabled_default is True
    assert ipv4_sensor_with_ip.available is True
    assert ipv4_sensor_with_ip.native_value == "192.168.1.1"

    ipv6_sensor_with_ip = next(
        s for s in address_sensors_with_ip if s.entity_description.key == "net_lan_ipv6"
    )
    assert ipv6_sensor_with_ip.entity_registry_enabled_default is False
    assert ipv6_sensor_with_ip.available is True
    assert ipv6_sensor_with_ip.native_value == "2001:db8::1"
    assert ipv6_sensor_with_ip.extra_state_attributes == {
        "dns_servers": "2001:4860:4860::8888",
        "ipv6_prefix": "2001:db8:abcd::/56",
        "ipv6_prefix_assignments": [
            {
                "prefix": "2001:db8::/64",
                "local_address": "2001:db8::1/64",
                "preferred": 50705,
                "valid": 50705,
            },
            {
                "prefix": "fd12:3456:789a::/64",
                "local_address": "fd12:3456:789a::1/64",
            },
        ],
    }

    address_sensors_no_ip = []
    _create_net_address_sensors(
        coordinator, entry, iface_no_ip_proto, address_sensors_no_ip
    )
    assert not any(
        s.entity_description.key == "net_wwan_ipv4" for s in address_sensors_no_ip
    )
    assert not any(
        s.entity_description.key == "net_wwan_ipv6" for s in address_sensors_no_ip
    )

    address_sensors_physical = []
    _create_net_address_sensors(
        coordinator, entry, iface_physical_only, address_sensors_physical
    )
    assert not any(
        s.entity_description.key == "net_lan1_ipv4" for s in address_sensors_physical
    )
    assert not any(
        s.entity_description.key == "net_lan1_ipv6" for s in address_sensors_physical
    )


def test_network_address_sensor_is_added_when_address_appears_later() -> None:
    """Address sensors are retried independently from one-time interface sensors."""
    from custom_components.openwrt.api.base import NetworkInterface
    from custom_components.openwrt.sensors.network import _async_setup_network_sensors

    coordinator = MagicMock()
    coordinator.hass = MagicMock()
    coordinator.data = OpenWrtData(
        network_interfaces=[NetworkInterface(name="lan", protocol="dhcp")]
    )
    entry = MagicMock()
    entry.entry_id = "test_entry"
    entry.options = {}
    tracked_keys: set[str] = set()
    entity_registry = MagicMock()
    entity_registry.async_get_entity_id.return_value = None

    with patch(
        "custom_components.openwrt.sensors.network.er.async_get",
        return_value=entity_registry,
    ):
        first_entities: list = []
        _async_setup_network_sensors(
            coordinator, entry, first_entities, MagicMock(), tracked_keys
        )
        assert not any(
            sensor.entity_description.key == "net_lan_ipv6" for sensor in first_entities
        )

        coordinator.data = OpenWrtData(
            network_interfaces=[
                NetworkInterface(
                    name="lan",
                    protocol="dhcp",
                    ipv6_address="2001:db8::1",
                )
            ]
        )
        second_entities: list = []
        _async_setup_network_sensors(
            coordinator, entry, second_entities, MagicMock(), tracked_keys
        )

        assert [
            sensor.entity_description.key
            for sensor in second_entities
            if sensor.entity_description.key.startswith("net_lan_")
        ] == ["net_lan_ipv6"]

        entity_registry.async_get_entity_id.return_value = "sensor.lan_ipv6"
        third_entities: list = []
        _async_setup_network_sensors(
            coordinator, entry, third_entities, MagicMock(), tracked_keys
        )
        assert not any(
            sensor.entity_description.key == "net_lan_ipv6" for sensor in third_entities
        )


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


async def test_temperature_sensor_returns_after_cleanup() -> None:
    """Test that a sensor removed by the cleanup comes back with a reading."""
    from custom_components.openwrt.sensor import async_setup_entry

    hass = MagicMock()
    entry = MagicMock()
    entry.entry_id = "test_entry"
    entry.data = {}
    entry.options = {}
    coordinator = MagicMock()
    coordinator.data = OpenWrtData(system_resources=SystemResources(temperature=61.4))
    hass.data = {"openwrt": {entry.entry_id: {"coordinator": coordinator}}}
    jobs: list = []
    hass.add_job = jobs.append
    add_entities = MagicMock()
    temp = MagicMock(
        domain="sensor",
        entity_id="sensor.router_temperature",
        unique_id="test_entry_temperature",
    )

    with (
        patch("custom_components.openwrt.sensor.er.async_get"),
        patch(
            "custom_components.openwrt.sensor.er.async_entries_for_config_entry",
            return_value=[temp],
        ),
    ):
        await async_setup_entry(hass, entry, add_entities)
        # The reading drops out before the queued cleanup runs
        coordinator.data.system_resources.temperature = None
        for job in jobs:
            job()

    add_entities.reset_mock()
    coordinator.data.system_resources.temperature = 62.0
    listener = coordinator.async_add_listener.call_args.args[0]
    listener()
    added = [
        e.entity_description.key for c in add_entities.call_args_list for e in c.args[0]
    ]
    assert "temperature" in added


@pytest.mark.parametrize(
    ("family", "interfaces", "last_update_success", "should_remove"),
    [
        ("ipv4", [("lan", "")], True, False),
        ("ipv6", [("lan", "")], True, False),
        ("ipv6", [("wan", "")], True, True),
        ("ipv6", [], True, False),
        ("ipv6", [("wan", "")], False, False),
    ],
)
async def test_network_address_cleanup_preserves_registry_when_address_is_missing(
    family: str,
    interfaces: list[tuple[str, str]],
    last_update_success: bool,
    should_remove: bool,
) -> None:
    """Only prune address entities when a successful snapshot omits the interface."""
    from custom_components.openwrt.api.base import NetworkInterface
    from custom_components.openwrt.sensor import async_setup_entry

    hass = MagicMock()
    entry = MagicMock()
    entry.entry_id = "test_entry"
    entry.data = {}
    entry.options = {}
    coordinator = MagicMock()
    coordinator.data = OpenWrtData(
        network_interfaces=[
            NetworkInterface(name=name, ipv6_address=address)
            for name, address in interfaces
        ]
    )
    coordinator.last_update_success = last_update_success
    coordinator.hass = hass
    hass.data = {"openwrt": {entry.entry_id: {"coordinator": coordinator}}}
    jobs: list = []
    hass.add_job = jobs.append
    entity_registry = MagicMock()
    address_entity = MagicMock(
        domain="sensor",
        entity_id=f"sensor.lan_{family}",
        unique_id=f"test_entry_net_lan_{family}",
    )

    with (
        patch(
            "custom_components.openwrt.sensor.er.async_get",
            return_value=entity_registry,
        ),
        patch(
            "custom_components.openwrt.sensor.er.async_entries_for_config_entry",
            return_value=[address_entity],
        ),
    ):
        await async_setup_entry(hass, entry, MagicMock())
        for job in jobs:
            job()

    assert entity_registry.async_remove.called is should_remove


async def test_ssh_ignores_a_zero_hwmon_reading() -> None:
    """Test that SSH skips a hwmon chip that always reads 0."""
    from custom_components.openwrt.api.ssh import SshClient

    client = SshClient(MagicMock(), MagicMock(), "192.0.2.1", "user", "pass")
    for raw, expected in (("0", None), ("48500", 48.5)):
        client._exec = AsyncMock(side_effect=["", raw])
        resources = SystemResources()
        await client._fetch_dynamic_thermals_ssh(resources)
        assert resources.temperature == expected
        assert bool(resources.temperatures) is (expected is not None)
