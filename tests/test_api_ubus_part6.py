"""Test the OpenWrt Ubus API client."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.openwrt.api.base import ConnectedDevice, IpNeighbor
from custom_components.openwrt.api.ubus import UbusClient


@pytest.fixture
@pytest.fixture
def ubus_client() -> UbusClient:
    """Fixture for Ubus client."""
    return UbusClient(
        MagicMock(),
        MagicMock(),
        host="192.168.1.1",
        username="ha-user",
        password="password",
    )


class MockResponse:
    def __init__(self, status, json_data, headers=None):
        self.status = status
        self._json_data = json_data
        self.headers = headers or {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        pass

    def raise_for_status(self):
        pass

    async def json(self):
        return self._json_data


@pytest.mark.asyncio
async def test_ubus_wireless_hostapd_fallback_empty_does_not_restore_clients(
    ubus_client: UbusClient,
):
    """Test that hostapd fallback with 0 clients prevents stale client restoration (#213)."""
    from custom_components.openwrt.api.base import (
        ConnectedDevice,
        OpenWrtData,
        WirelessInterface,
    )
    from custom_components.openwrt.api.ubus.exceptions import UbusError

    ubus_client._session_id = "test_token"
    ubus_client._connected = True
    ubus_client.packages.wireless = True
    ubus_client.trust_bridge_fdb = False
    ubus_client._list_objects = AsyncMock(return_value=["hostapd.phy0-ap0"])

    prev_dev = ConnectedDevice(
        mac="aa:bb:cc:dd:ee:ff",
        connected=True,
        is_wireless=True,
        interface="default_radio0",
    )
    ubus_client.coordinator = MagicMock()
    ubus_client.coordinator.data = OpenWrtData(all_connected_devices=[prev_dev])

    mock_ifaces = [
        WirelessInterface(
            name="default_radio0",
            section="default_radio0",
            ssid="TestSSID",
            band="2.4 GHz",
        ),
    ]

    with (
        patch.object(
            ubus_client,
            "get_wireless_interfaces",
            new_callable=AsyncMock,
            return_value=mock_ifaces,
        ),
        patch.object(ubus_client, "_call", new_callable=AsyncMock) as mock_call,
        patch.object(
            ubus_client, "get_dhcp_leases", new_callable=AsyncMock, return_value=[]
        ),
        patch.object(
            ubus_client, "get_ip_neighbors", new_callable=AsyncMock, return_value=[]
        ),
    ):

        def call_side_effect(object_name, method, params=None, *args, **kwargs):
            if object_name == "iwinfo":
                raise UbusError("Device not found")
            if object_name == "hostapd.default_radio0":
                raise UbusError("Object not found")
            if object_name == "hostapd.phy0-ap0" and method == "get_clients":
                return {"clients": {}}
            return {}

        mock_call.side_effect = call_side_effect

        devices = await ubus_client.get_connected_devices()
        assert not any(d.mac == "aa:bb:cc:dd:ee:ff" and d.connected for d in devices)


@pytest.mark.asyncio
async def test_ubus_download_file_permission_fallback(ubus_client: UbusClient) -> None:
    """Fall back to command download when ubus file.read is denied."""
    from custom_components.openwrt.api.ubus.exceptions import UbusPermissionError

    with (
        patch.object(
            ubus_client,
            "_call",
            new_callable=AsyncMock,
            side_effect=UbusPermissionError("Access denied"),
        ),
        patch.object(
            ubus_client,
            "_download_file_via_command",
            new_callable=AsyncMock,
            return_value=True,
        ) as mock_fallback,
    ):
        ok = await ubus_client.download_file(
            "/tmp/backup.tar.gz", "/local/backup.tar.gz"
        )
        assert ok is True
        mock_fallback.assert_awaited_once_with(
            "/tmp/backup.tar.gz", "/local/backup.tar.gz", ubus_client.execute_command
        )


_DHCP_SECTIONS = {
    "cfg01411c": {".type": "dnsmasq", ".name": "cfg01411c", "domain": "lan"},
    "cfg05fe63": {
        ".type": "host",
        ".name": "cfg05fe63",
        "mac": "4C:3B:DF:1F:DC:0F",
        "ip": "192.168.1.11",
        "name": "xbox",
    },
    "cfg06fe63": {
        ".type": "host",
        ".name": "cfg06fe63",
        "mac": ["A8:23:FE:7A:5D:12", "00:51:ED:9B:49:F4"],
        "name": "tv",
    },
}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "uci_response",
    [
        # What ubus returns: the sections sit under "values"
        {"values": _DHCP_SECTIONS},
        # Sections at the top level, as the parser expected before
        _DHCP_SECTIONS,
    ],
)
async def test_ubus_static_leases_name_devices(
    ubus_client: UbusClient, uci_response
) -> None:
    """Test static DHCP host entries name clients that hold no lease."""
    lease_named = ConnectedDevice(mac="4c:3b:df:1f:dc:0f", hostname="xbox-lease")
    devices = {lease_named.mac: lease_named}

    with patch.object(
        ubus_client, "_call", new_callable=AsyncMock, return_value=uci_response
    ) as mock_call:
        await ubus_client._get_devices_from_static_leases(devices)

    mock_call.assert_awaited_once_with("uci", "get", {"config": "dhcp"})
    assert set(devices) == {
        "4c:3b:df:1f:dc:0f",
        "a8:23:fe:7a:5d:12",
        "00:51:ed:9b:49:f4",
    }
    # A device already known from its lease keeps the lease's name
    assert devices["4c:3b:df:1f:dc:0f"] is lease_named
    assert devices["4c:3b:df:1f:dc:0f"].hostname == "xbox-lease"
    assert devices["a8:23:fe:7a:5d:12"].hostname == "tv"
    assert devices["00:51:ed:9b:49:f4"].hostname == "tv"
    assert devices["00:51:ed:9b:49:f4"].connected is False


@pytest.mark.asyncio
async def test_ubus_static_leases_skip_invalid_hosts(ubus_client: UbusClient) -> None:
    """Test host entries dnsmasq would not hand out never become devices."""
    sections = {
        "wildcard": {".type": "host", "mac": "00:11:22:*:*:*", "name": "any"},
        "disabled": {
            ".type": "host",
            "mac": "02:00:00:00:00:01",
            "name": "off",
            "enable": "0",
        },
        "blocked": {
            ".type": "host",
            "mac": "02:00:00:00:00:02",
            "name": "blocked",
            "ip": "ignore",
        },
        "list_ip": {
            ".type": "host",
            "mac": "02-00-00-00-00-03",
            "name": "odd",
            "ip": ["192.168.1.3", "192.168.1.4"],
        },
    }
    devices: dict[str, ConnectedDevice] = {}

    with patch.object(
        ubus_client, "_call", new_callable=AsyncMock, return_value={"values": sections}
    ):
        await ubus_client._get_devices_from_static_leases(devices)

    # Dashes are normalised; a list is no address
    assert set(devices) == {"02:00:00:00:00:03"}
    assert devices["02:00:00:00:00:03"].ip == ""


@pytest.mark.asyncio
async def test_ubus_static_leases_skipped_without_dhcp(
    ubus_client: UbusClient,
) -> None:
    """Test an access point without a DHCP server publishes no host entries."""
    ubus_client.dhcp_software = "none"
    devices: dict[str, ConnectedDevice] = {}

    with patch.object(ubus_client, "_call", new_callable=AsyncMock) as mock_call:
        await ubus_client._get_devices_from_static_leases(devices)

    mock_call.assert_not_awaited()
    assert devices == {}


@pytest.mark.asyncio
async def test_ubus_neighbor_fills_ip_of_static_host(ubus_client: UbusClient) -> None:
    """Test a static host entry without an ip takes the address ARP shows."""
    devices = {
        "aa:bb:cc:00:00:01": ConnectedDevice(
            mac="aa:bb:cc:00:00:01", hostname="nas", connected=False
        ),
        "aa:bb:cc:00:00:02": ConnectedDevice(
            mac="aa:bb:cc:00:00:02", ip="192.168.1.20", connected=False
        ),
    }
    neighbors = [
        IpNeighbor(
            ip="192.168.1.10",
            mac="AA:BB:CC:00:00:01",
            interface="br-lan",
            state="REACHABLE",
        ),
        IpNeighbor(
            ip="192.168.1.99",
            mac="aa:bb:cc:00:00:02",
            interface="br-lan",
            state="REACHABLE",
        ),
    ]

    with patch.object(
        ubus_client, "get_ip_neighbors", new_callable=AsyncMock, return_value=neighbors
    ):
        await ubus_client._merge_neighbor_data(devices)

    assert devices["aa:bb:cc:00:00:01"].ip == "192.168.1.10"
    assert devices["aa:bb:cc:00:00:01"].connected is True
    # An address the device already has is kept
    assert devices["aa:bb:cc:00:00:02"].ip == "192.168.1.20"
