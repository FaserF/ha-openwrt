"""Test the OpenWrt Ubus API client."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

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
async def test_ubus_wps_status_and_control(ubus_client: UbusClient):
    """Test get_wps_status, set_wps, and trigger_wps_push via ubus."""
    ubus_client.packages.wireless = True

    # 1. Test get_wps_status via network.wireless status
    with patch.object(ubus_client, "_call", new_callable=AsyncMock) as mock_call:
        mock_call.side_effect = lambda obj, method, *args, **kwargs: {
            ("network.wireless", "status"): {
                "radio0": {"interfaces": [{"ifname": "wlan0"}]}
            },
            ("hostapd.wlan0", "wps_status"): {"pbc_status": "Active"},
        }.get((obj, method), {})

        status = await ubus_client.get_wps_status()
        assert status.enabled is True
        assert status.status == "Active"

    # 2. Test fallback to _list_objects when network.wireless fails
    from custom_components.openwrt.api.ubus import UbusError

    with (
        patch.object(ubus_client, "_call", new_callable=AsyncMock) as mock_call,
        patch.object(
            ubus_client,
            "_list_objects",
            new_callable=AsyncMock,
            return_value=["hostapd.wlan0"],
        ),
    ):

        def fallback_call(obj, method, *args, **kwargs):
            if obj == "network.wireless":
                raise UbusError("Not accepted")
            if obj == "hostapd.wlan0" and method == "wps_status":
                return {"pbc_status": "Active"}
            if obj == "hostapd.wlan0" and method == "wps_start":
                return {}
            return {}

        mock_call.side_effect = fallback_call

        status = await ubus_client.get_wps_status()
        assert status.enabled is True
        assert status.status == "Active"

        res = await ubus_client.set_wps(True)
        assert res is True

    # 3. Test trigger_wps_push tries wps_start first, then wps_push
    with patch.object(ubus_client, "_call", new_callable=AsyncMock) as mock_call:
        mock_call.return_value = {}
        res = await ubus_client.trigger_wps_push("wlan0")
        assert res is True
        mock_call.assert_called_with("hostapd.wlan0", "wps_start")


@pytest.mark.asyncio
async def test_ubus_set_wireless_network_enabled_resolves_wifinet_section(
    ubus_client: UbusClient,
) -> None:
    """Test that set_wireless_network_enabled resolves wifinet3 to the correct UCI section."""
    uci_data = {
        "values": {
            "radio0": {".type": "wifi-device"},
            "radio1": {".type": "wifi-device"},
            "default_radio0": {
                ".type": "wifi-iface",
                "device": "radio0",
                "mode": "ap",
                "ssid": "SSID0",
            },
            "cfg02e1b1": {
                ".type": "wifi-iface",
                "device": "radio0",
                "mode": "ap",
                "ssid": "SSID1",
            },
            "cfg03e1b2": {
                ".type": "wifi-iface",
                "device": "radio1",
                "mode": "ap",
                "ssid": "SSID2",
            },
            "cfg04e1b3": {
                ".type": "wifi-iface",
                "device": "radio1",
                "mode": "ap",
                "ssid": "SSID3",
            },
        }
    }

    recorded_calls = []

    async def mock_call(obj, method, params=None):
        recorded_calls.append((obj, method, params))
        if obj == "uci" and method == "get":
            return uci_data
        return {}

    with patch.object(ubus_client, "_call", side_effect=mock_call):
        # wifinet3 is the 4th wifi-iface section (index 3) -> cfg04e1b3
        success = await ubus_client.set_wireless_network_enabled(
            "wifinet3", "radio1", True, disable_radio=False
        )
        assert success is True

        # Verify uci set was called for cfg04e1b3, not wifinet3
        set_calls = [
            params
            for obj, method, params in recorded_calls
            if obj == "uci" and method == "set"
        ]
        assert any(
            c.get("section") == "cfg04e1b3" and c.get("values") == {"disabled": "0"}
            for c in set_calls
        )
        assert not any(c.get("section") == "wifinet3" for c in set_calls)


@pytest.mark.asyncio
async def test_ubus_set_wireless_network_enabled_resolves_wifinet_by_radio_and_ssid(
    ubus_client: UbusClient,
) -> None:
    """Test resolving wifinet when global index is out of bounds or radio-scoped."""
    uci_data = {
        "values": {
            "radio0": {".type": "wifi-device"},
            "radio1": {".type": "wifi-device"},
            "cfg01": {
                ".type": "wifi-iface",
                "device": "radio0",
                "mode": "ap",
                "ssid": "Home",
            },
            "cfg02": {
                ".type": "wifi-iface",
                "device": "radio1",
                "mode": "ap",
                "ssid": "Guest_5G",
            },
        }
    }

    recorded_calls = []

    async def mock_call(obj, method, params=None):
        recorded_calls.append((obj, method, params))
        if obj == "uci" and method == "get":
            return uci_data
        return {}

    with patch.object(ubus_client, "_call", side_effect=mock_call):
        # wifinet6 is out of index bounds, but ssid="Guest_5G" matches cfg02
        success = await ubus_client.set_wireless_network_enabled(
            "wifinet6", "radio1", True, disable_radio=False, ssid="Guest_5G"
        )
        assert success is True

        set_calls = [
            params
            for obj, method, params in recorded_calls
            if obj == "uci" and method == "set"
        ]
        assert any(
            c.get("section") == "cfg02" and c.get("values") == {"disabled": "0"}
            for c in set_calls
        )
        assert not any(c.get("section") == "wifinet6" for c in set_calls)


@pytest.mark.asyncio
async def test_ubus_set_wireless_network_enabled_resolves_kernel_ifname(
    ubus_client: UbusClient,
) -> None:
    """Test resolving dynamic kernel ifname (e.g. phy1-ap1) via network.wireless status."""
    uci_data = {
        "values": {
            "radio0": {".type": "wifi-device"},
            "radio1": {".type": "wifi-device"},
            "default_radio0": {
                ".type": "wifi-iface",
                "device": "radio0",
                "mode": "ap",
                "ssid": "Home",
            },
            "wifinet1": {
                ".type": "wifi-iface",
                "device": "radio1",
                "mode": "ap",
                "ssid": "Guest_5G",
            },
        }
    }
    wireless_status = {
        "radio1": {
            "interfaces": [
                {
                    "section": "wifinet1",
                    "ifname": "phy1-ap1",
                    "config": {"mode": "ap", "ssid": "Guest_5G"},
                }
            ]
        }
    }

    recorded_calls = []

    async def mock_call(obj, method, params=None):
        recorded_calls.append((obj, method, params))
        if obj == "uci" and method == "get":
            return uci_data
        if obj == "network.wireless" and method == "status":
            return wireless_status
        return {}

    with patch.object(ubus_client, "_call", side_effect=mock_call):
        success = await ubus_client.set_wireless_network_enabled(
            "phy1-ap1", "radio1", False, disable_radio=False, ssid="Guest_5G"
        )
        assert success is True

        set_calls = [
            params
            for obj, method, params in recorded_calls
            if obj == "uci" and method == "set"
        ]
        assert any(
            c.get("section") == "wifinet1" and c.get("values") == {"disabled": "1"}
            for c in set_calls
        )
        assert not any(c.get("section") == "phy1-ap1" for c in set_calls)


@pytest.mark.asyncio
async def test_ubus_set_wireless_network_enabled_succeeds_even_if_notify_fails(
    ubus_client: UbusClient,
) -> None:
    """Test that wireless switch toggle succeeds even if network.wireless notify errors."""
    uci_data = {
        "values": {
            "default_radio0": {
                ".type": "wifi-iface",
                "device": "radio0",
                "mode": "ap",
                "ssid": "Home",
            },
        }
    }

    async def mock_call(obj, method, params=None):
        if obj == "uci" and method == "get":
            return uci_data
        if obj == "network.wireless" and method == "notify":
            from custom_components.openwrt.api.ubus import UbusError

            raise UbusError("Invalid argument")
        return {}

    with patch.object(ubus_client, "_call", side_effect=mock_call):
        success = await ubus_client.set_wireless_network_enabled(
            "default_radio0", "radio0", True, disable_radio=False, ssid="Home"
        )
        assert success is True


@pytest.mark.asyncio
async def test_ubus_set_access_control_blocked_conntrack_failure(
    ubus_client: UbusClient,
):
    """Test set_access_control_blocked returns True even if conntrack flush fails (best-effort)."""
    with (
        patch.object(
            ubus_client, "get_access_control", new_callable=AsyncMock, return_value=[]
        ),
        patch.object(
            ubus_client,
            "_call",
            new_callable=AsyncMock,
            return_value={"section": "cfg123"},
        ),
        patch.object(
            ubus_client, "execute_command", new_callable=AsyncMock, return_value="RC=0"
        ),
        patch.object(
            ubus_client,
            "_flush_conntrack_for_mac",
            new_callable=AsyncMock,
            return_value=False,
        ) as mock_flush,
    ):
        result = await ubus_client.set_access_control_blocked("AA:BB:CC:DD:EE:FF", True)

    assert result is True
    mock_flush.assert_called_once_with("AA:BB:CC:DD:EE:FF")


@pytest.mark.asyncio
async def test_ubus_set_access_control_blocked_conntrack_success(
    ubus_client: UbusClient,
):
    """Test set_access_control_blocked returns True when conntrack flush succeeds."""
    with (
        patch.object(
            ubus_client, "get_access_control", new_callable=AsyncMock, return_value=[]
        ),
        patch.object(
            ubus_client,
            "_call",
            new_callable=AsyncMock,
            return_value={"section": "cfg123"},
        ),
        patch.object(
            ubus_client, "execute_command", new_callable=AsyncMock, return_value="RC=0"
        ),
        patch.object(
            ubus_client,
            "_flush_conntrack_for_mac",
            new_callable=AsyncMock,
            return_value=True,
        ) as mock_flush,
    ):
        result = await ubus_client.set_access_control_blocked("AA:BB:CC:DD:EE:FF", True)

    assert result is True
    mock_flush.assert_called_once_with("AA:BB:CC:DD:EE:FF")


@pytest.mark.asyncio
async def test_ubus_bridge_fdb_stale_arp_wired_device_disconnected(
    ubus_client: UbusClient,
):
    """Test that a wired device with STALE ARP absent from bridge FDB is marked disconnected when trust_bridge_fdb is enabled."""
    from custom_components.openwrt.api.base import ConnectedDevice

    ubus_client.trust_stale_arp = True
    ubus_client.trust_bridge_fdb = True

    devices = {
        "aa:bb:cc:dd:ee:01": ConnectedDevice(
            mac="aa:bb:cc:dd:ee:01",
            ip="192.168.1.101",
            interface="br-lan",
            connected=True,
            is_wireless=False,
            neighbor_state="STALE",
        ),
        "aa:bb:cc:dd:ee:02": ConnectedDevice(
            mac="aa:bb:cc:dd:ee:02",
            ip="192.168.1.102",
            interface="br-lan",
            connected=True,
            is_wireless=False,
            neighbor_state="REACHABLE",
        ),
    }

    device_status = {"br-lan": {"up": True, "type": "bridge"}}
    fdb_entries = [{"mac": "aa:bb:cc:dd:ee:02", "port": "lan1", "age": 10}]

    async def mock_call(obj, method, params=None):
        if obj == "network.device" and method == "status":
            return device_status
        if obj == "network.device" and method == "fdb":
            return fdb_entries
        return {}

    with patch.object(ubus_client, "_call", side_effect=mock_call):
        await ubus_client._process_bridge_fdb(devices)

    assert devices["aa:bb:cc:dd:ee:01"].connected is False
    assert devices["aa:bb:cc:dd:ee:02"].connected is True
