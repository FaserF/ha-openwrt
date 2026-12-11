"""Tests for device network, subnet, and VLAN attribute resolution."""

from __future__ import annotations

from custom_components.openwrt.api.models import (
    ConnectedDevice,
    NetworkInterface,
    OpenWrtData,
)
from custom_components.openwrt.helpers import resolve_device_network_info


def test_resolve_device_network_info_by_interface_and_vlan() -> None:
    """Match device interface to network interface and extract subnet + VLAN."""
    data = OpenWrtData(
        network_interfaces=[
            NetworkInterface(
                name="iot",
                device="br-lan.20",
                ipv4_address="192.0.2.1/24",
            ),
        ]
    )
    device = ConnectedDevice(
        mac="aa:bb:cc:dd:ee:ff",
        ip="192.0.2.42",
        interface="br-lan.20",
    )

    assert resolve_device_network_info(data, device) == {
        "network": "iot",
        "subnet": "192.0.2.0/24",
        "vlan": 20,
    }


def test_resolve_device_network_info_by_ip_cidr() -> None:
    """Fall back to CIDR matching when device.interface is a wireless ifname."""
    data = OpenWrtData(
        network_interfaces=[
            NetworkInterface(
                name="guest",
                device="br-guest",
                ipv4_address="198.51.100.1/24",
            ),
        ]
    )
    device = ConnectedDevice(
        mac="11:22:33:44:55:66",
        ip="198.51.100.15",
        interface="phy0-ap1",
    )

    assert resolve_device_network_info(data, device) == {
        "network": "guest",
        "subnet": "198.51.100.0/24",
    }


def test_resolve_device_network_info_handles_missing_data() -> None:
    """Return empty dict when coordinator data, device, or IP is missing/invalid."""
    assert resolve_device_network_info(None, None) == {}
    data = OpenWrtData(network_interfaces=[])
    device = ConnectedDevice(mac="aa:bb:cc:dd:ee:ff", ip="not-an-ip", interface="eth0")
    assert resolve_device_network_info(data, device) == {}
