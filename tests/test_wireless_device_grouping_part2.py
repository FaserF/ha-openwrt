"""Tests for wireless interface discovery and Access Point device grouping."""

from unittest.mock import MagicMock, call, patch

import pytest

from custom_components.openwrt.api.ubus import UbusClient
from custom_components.openwrt.const import DOMAIN
from custom_components.openwrt.coordinator import OpenWrtDataCoordinator

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
@pytest.fixture
def ubus_client() -> UbusClient:
    """Return a minimal UbusClient for testing."""
    client = UbusClient(
        MagicMock(), MagicMock(), host="192.168.1.1", username="root", password="secret"
    )
    client._session_id = "test-token"
    client.packages.wireless = True
    return client


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

VELOP_WIRELESS_STATUS = {
    "radio0": {
        "up": True,
        "disabled": False,
        "config": {"htmode": "VHT80", "hwmode": "11a", "txpower": 23},
        "interfaces": [
            {
                "section": "default_radio0",
                "ifname": "phy0-ap0",
                "config": {"mode": "ap", "ssid": "MyNet-Guest", "encryption": "psk2"},
            }
        ],
    },
    "radio1": {
        "up": True,
        "disabled": False,
        "config": {"htmode": "HT40", "hwmode": "11g", "txpower": 20},
        "interfaces": [
            {
                "section": "default_radio1",
                "ifname": "phy1-ap0",
                "config": {"mode": "ap", "ssid": "MyNet", "encryption": "psk2"},
            },
            {
                "section": "wifinet1",
                "ifname": "phy1-ap1",
                "config": {"mode": "ap", "ssid": "MyNet-Guest", "encryption": "psk2"},
            },
            {
                "section": "wifinet2",
                "ifname": "phy1-ap2",
                "config": {"mode": "ap", "ssid": "MyNet-IoT", "encryption": "psk2"},
            },
        ],
    },
    "radio2": {
        "up": True,
        "disabled": False,
        "config": {"htmode": "VHT80", "hwmode": "11a", "txpower": 23},
        "interfaces": [
            {
                "section": "default_radio2",
                "ifname": "phy2-ap0",
                "config": {"mode": "ap", "ssid": "MyNet", "encryption": "psk2"},
            }
        ],
    },
}

VELOP_IWINFO_DEVICES = {
    "devices": ["phy1-ap1", "phy0-ap0", "phy1-ap2", "phy1-ap0", "phy2-ap0"]
}

IWINFO_INFO = {
    "phy0-ap0": {
        "ssid": "MyNet-Guest",
        "bssid": "AA:BB:CC:DD:EE:01",
        "channel": 149,
        "frequency": 5745,
    },
    "phy1-ap0": {
        "ssid": "MyNet",
        "bssid": "AA:BB:CC:DD:EE:02",
        "channel": 11,
        "frequency": 2462,
    },
    "phy1-ap1": {
        "ssid": "MyNet-Guest",
        "bssid": "AA:BB:CC:DD:EE:03",
        "channel": 11,
        "frequency": 2462,
    },
    "phy1-ap2": {
        "ssid": "MyNet-IoT",
        "bssid": "AA:BB:CC:DD:EE:04",
        "channel": 11,
        "frequency": 2462,
    },
    "phy2-ap0": {
        "ssid": "MyNet",
        "bssid": "AA:BB:CC:DD:EE:05",
        "channel": 36,
        "frequency": 5180,
    },
}


async def _mock_call(obj: str, method: str, params: dict | None = None):
    """Simulate ubus _call responses for the Velop scenario."""
    if obj == "network.wireless" and method == "status":
        return VELOP_WIRELESS_STATUS
    if obj == "iwinfo" and method == "devices":
        return VELOP_IWINFO_DEVICES
    if obj == "iwinfo" and method == "info":
        device = (params or {}).get("device", "")
        return IWINFO_INFO.get(device, {})
    if obj == "iwinfo" and method == "assoclist":
        return {"results": []}
    return {}


@pytest.mark.asyncio
async def test_coordinator_orphan_cleanup_ghost_sections(hass):
    """Verify that coordinator cleans up ghost devices with section-based identifiers."""
    from custom_components.openwrt.api.base import DeviceInfo, OpenWrtData

    config_entry = MagicMock()
    config_entry.entry_id = "test_entry"
    config_entry.unique_id = "router_mac"
    config_entry.data = {"host": "192.168.1.1"}
    config_entry.options = {}

    client = MagicMock()
    coordinator = OpenWrtDataCoordinator(hass, config_entry, client)
    coordinator.router_id = "router_mac"

    # Mock device registry
    device_registry = MagicMock()
    device_registry.devices = {}

    # 1. Create a ghost device with a section-based identifier
    ghost_id = "router_mac_ap_default_radio0"
    ghost_dev = MagicMock()
    ghost_dev.id = "ghost_dev_id"
    ghost_dev.name = "AP default_radio0"
    ghost_dev.identifiers = {(DOMAIN, ghost_id)}
    ghost_dev.config_entries = {config_entry.entry_id}
    ghost_dev.via_device_id = "router_dev_id"
    device_registry.devices["ghost_dev_id"] = ghost_dev

    # 2. Create the main router device
    router_dev = MagicMock()
    router_dev.id = "router_dev_id"
    router_dev.identifiers = {(DOMAIN, "router_mac")}
    router_dev.config_entries = {config_entry.entry_id}
    device_registry.devices["router_dev_id"] = router_dev

    device_registry.async_get_device.return_value = router_dev

    # 3. Setup coordinator data (no wireless interfaces to ensure cleanup)
    data = OpenWrtData()
    data.device_info = DeviceInfo(mac_address="router_mac")
    data.wireless_interfaces = []

    device_registry.async_get_or_create.return_value = MagicMock(
        id="router_dev_id", name="router", manufacturer="OpenWrt", model="OpenWrt"
    )
    device_registry.async_update_device.return_value = None

    with (
        patch(
            "homeassistant.helpers.device_registry.async_get",
            return_value=device_registry,
        ),
        patch(
            "custom_components.openwrt.coordinator.format_ap_device_id",
            side_effect=lambda r, s: f"{r}_ap_{s}",
        ),
        patch(
            "custom_components.openwrt.coordinator.dr.async_entries_for_config_entry",
            return_value=[ghost_dev, router_dev],
        ),
    ):
        await coordinator._async_update_device_registry(data)

    # 4. Verify ghost device was removed
    device_registry.async_remove_device.assert_called_with("ghost_dev_id")


def test_router_id_mac_formatting_prevents_duplicate_ap():
    """Verify that MAC address formatting in unique_id ensures stable router and AP device identification."""
    from custom_components.openwrt.helpers import (
        _router_id,
        format_ap_device_id,
        format_ap_name,
        format_radio_device_id,
    )

    # 1. Test helper extraction formatting
    config_entry = MagicMock()
    config_entry.unique_id = "020000000001"
    config_entry.data = {"host": "192.168.1.1"}

    # Extract router ID should format the MAC
    assert _router_id(config_entry) == "02:00:00:00:00:01"

    # Format AP device ID should use the formatted MAC
    assert (
        format_ap_device_id(config_entry, "stable_ssid_5 GHz")
        == "02:00:00:00:00:01_ap_stable_ssid_5 GHz"
    )
    assert (
        format_radio_device_id(config_entry, "radio0")
        == "02:00:00:00:00:01_radio_radio0"
    )
    assert format_ap_name("Main", "2.4 GHz") == "SSID Main (2.4 GHz)"
    assert format_ap_name("Main", "") == "SSID Main"


def test_format_radio_name_normalizes_uci_band_aliases() -> None:
    """Use concise frequency names for raw and previously formatted UCI bands."""
    from custom_components.openwrt.helpers import format_radio_name

    assert format_radio_name("radio0", "2.4 GHz") == "2.4 GHz"
    assert format_radio_name("radio0", "2g") == "2.4 GHz"
    assert format_radio_name("radio0", "2g GHz") == "2.4 GHz"
    assert format_radio_name("radio1", "5g") == "5 GHz"
    assert format_radio_name("radio2", "6g") == "6 GHz"
    assert format_radio_name("radio0", "") == "radio0"


@pytest.mark.asyncio
async def test_coordinator_preserves_active_radio_device(hass):
    """Keep a configured physical radio during registry cleanup."""
    from custom_components.openwrt.api.base import (
        DeviceInfo,
        OpenWrtData,
        WirelessInterface,
    )

    config_entry = MagicMock()
    config_entry.entry_id = "test_entry"
    config_entry.unique_id = "router_mac"
    config_entry.data = {"host": "192.0.2.1"}
    config_entry.options = {}
    coordinator = OpenWrtDataCoordinator(hass, config_entry, MagicMock())
    coordinator.router_id = "router_mac"

    router_dev = MagicMock()
    router_dev.id = "router_dev_id"
    router_dev.identifiers = {(DOMAIN, "router_mac")}

    radio_dev = MagicMock()
    radio_dev.id = "radio_dev_id"
    radio_dev.name = "Radio radio0 (2.4 GHz)"
    radio_dev.identifiers = {(DOMAIN, "router_mac_radio_radio0")}
    radio_dev.config_entries = {"test_entry"}
    radio_dev.via_device_id = "router_dev_id"
    radio_dev.disabled_by = None
    radio_dev.entry_type = None
    radio_dev.manufacturer = "OpenWrt"
    radio_dev.model = "Wireless Radio"

    device_registry = MagicMock()
    device_registry.devices = {
        router_dev.id: router_dev,
        radio_dev.id: radio_dev,
    }
    device_registry.async_get_device.return_value = router_dev
    device_registry.async_get_or_create.return_value = router_dev
    device_registry.async_get_or_create_child.return_value = radio_dev

    data = OpenWrtData(
        device_info=DeviceInfo(mac_address="router_mac"),
        wireless_interfaces=[
            WirelessInterface(
                name="phy0-ap0",
                ssid="Test",
                radio="radio0",
                band="2.4 GHz",
            )
        ],
    )

    with patch(
        "homeassistant.helpers.device_registry.async_get",
        return_value=device_registry,
    ):
        await coordinator._async_update_device_registry(data)

    device_registry.async_remove_device.assert_not_called()
    device_registry.async_update_device.assert_any_call(
        "radio_dev_id",
        name="2.4 GHz",
    )
    created_identifiers = [
        identifier
        for call in device_registry.async_get_or_create_child.call_args_list
        for identifier in call.kwargs.get("identifiers", set())
    ]
    assert (DOMAIN, "router_mac_radio_radio0") in created_identifiers
    assert (DOMAIN, "router_mac_ap_radio0_Test_2.4 GHz") in created_identifiers
    ap_call = next(
        call
        for call in device_registry.async_get_or_create_child.call_args_list
        if (DOMAIN, "router_mac_ap_radio0_Test_2.4 GHz")
        in call.kwargs.get("identifiers", set())
    )
    assert ap_call.kwargs["name"] == "SSID Test (2.4 GHz)"
    assert ap_call.kwargs["parent_device_id"] == "router_dev_id"


def test_coordinator_reparents_existing_wireless_client_to_ssid(hass) -> None:
    """Move an existing client device below its currently associated SSID."""
    from custom_components.openwrt.api.base import ConnectedDevice, OpenWrtData

    config_entry = MagicMock()
    config_entry.entry_id = "test_entry"
    config_entry.unique_id = "router_mac"
    config_entry.data = {"host": "192.0.2.1"}
    config_entry.options = {}
    coordinator = OpenWrtDataCoordinator(hass, config_entry, MagicMock())

    client = MagicMock(id="client_id", via_device_id="router_id")
    ssid = MagicMock(id="ssid_id")
    registry = MagicMock()
    registry.async_get_device_by_identifier.side_effect = [client, ssid]
    data = OpenWrtData(
        connected_devices=[
            ConnectedDevice(
                mac="02:00:00:00:00:01",
                interface="phy0-ap0",
                is_wireless=True,
                connected=True,
            )
        ]
    )

    with patch(
        "custom_components.openwrt.coordinator.get_via_device",
        return_value=(DOMAIN, "router_mac_ap_Main_2.4 GHz"),
    ):
        coordinator._async_reparent_connected_devices(data, registry)

    registry.async_update_device.assert_called_once_with(
        "client_id", via_device_id="ssid_id"
    )
    registry.async_get_device.assert_not_called()


def test_coordinator_reparents_with_legacy_device_registry(hass) -> None:
    """Retain compatibility with HA releases before scoped registry lookups."""
    from custom_components.openwrt.api.base import ConnectedDevice, OpenWrtData

    config_entry = MagicMock()
    config_entry.entry_id = "test_entry"
    config_entry.unique_id = "router_mac"
    config_entry.data = {"host": "192.0.2.1"}
    config_entry.options = {}
    coordinator = OpenWrtDataCoordinator(hass, config_entry, MagicMock())

    client = MagicMock(id="client_id", via_device_id="router_id")
    ssid = MagicMock(id="ssid_id")
    registry = MagicMock(spec=["async_get_device", "async_update_device"])
    registry.async_get_device.side_effect = [client, ssid]
    data = OpenWrtData(
        connected_devices=[
            ConnectedDevice(
                mac="02:00:00:00:00:01",
                interface="phy0-ap0",
                is_wireless=True,
                connected=True,
            )
        ]
    )

    with patch(
        "custom_components.openwrt.coordinator.get_via_device",
        return_value=(DOMAIN, "router_mac_ap_Main_2.4 GHz"),
    ):
        coordinator._async_reparent_connected_devices(data, registry)

    assert registry.async_get_device.call_args_list == [
        call(identifiers={(DOMAIN, "02:00:00:00:00:01")}),
        call(identifiers={(DOMAIN, "router_mac_ap_Main_2.4 GHz")}),
    ]
    registry.async_update_device.assert_called_once_with(
        "client_id", via_device_id="ssid_id"
    )


def test_use_hostname_as_name_option() -> None:
    """Validate optional router hostname & subdevice name prefixing (#234)."""
    from custom_components.openwrt.const import CONF_USE_HOSTNAME_AS_NAME
    from custom_components.openwrt.helpers import (
        format_subdevice_name,
        resolve_router_name,
    )

    device_info = MagicMock(hostname="gw-office", model="GL-MT6000")
    entry_default = MagicMock(title="192.168.1.1", options={})
    entry_hostname = MagicMock(
        title="192.168.1.1",
        options={CONF_USE_HOSTNAME_AS_NAME: True},
    )

    assert resolve_router_name(entry_default, device_info) == "GL-MT6000"
    assert format_subdevice_name("5 GHz", entry_default, "GL-MT6000") == "5 GHz"

    assert resolve_router_name(entry_hostname, device_info) == "gw-office"
    assert (
        format_subdevice_name("5 GHz", entry_hostname, "gw-office") == "gw-office 5 GHz"
    )
