"""Test the OpenWrt Ubus API client."""

from unittest.mock import AsyncMock, MagicMock, call, patch

import pytest

from custom_components.openwrt.api.ubus import UbusClient, UbusError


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
async def test_ubus_wireless_skips_info_for_luci_admin_proxy(
    ubus_client: UbusClient,
):
    """Test avoiding iwinfo info calls that hang GL.iNet's LuCI proxy."""
    ubus_client.packages.wireless = True
    ubus_client._ubus_path = "/cgi-bin/luci/admin/ubus"

    with patch.object(ubus_client, "_call", new_callable=AsyncMock) as mock_call:

        def call_side_effect(object_name, method, *args, **kwargs):
            if object_name == "network.wireless" and method == "status":
                return {
                    "wifi0": {
                        "config": {"band": "2g", "hwmode": "11beg"},
                        "interfaces": [
                            {
                                "section": "iot2g",
                                "ifname": "wlan06",
                                "config": {"ssid": "Test"},
                            }
                        ],
                    }
                }
            if object_name == "iwinfo" and method == "devices":
                return ["wifi0", "wlan06"]
            if object_name == "iwinfo" and method == "info":
                pytest.fail("iwinfo info must not be called through this proxy")
            if object_name == "iwinfo" and method == "assoclist":
                return {"results": [{"mac": "00:11:22:33:44:55"}]}
            return {}

        mock_call.side_effect = call_side_effect

        interfaces = await ubus_client.get_wireless_interfaces()

    assert len(interfaces) == 1
    assert interfaces[0].name == "wlan06"
    assert interfaces[0].clients_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("enabled", "disable_radio", "radio_state"),
    [(True, False, "0"), (False, True, "1")],
)
async def test_ubus_coordinates_ssid_and_radio_in_one_transaction(
    ubus_client: UbusClient,
    enabled: bool,
    disable_radio: bool,
    radio_state: str,
) -> None:
    """Commit the SSID and required radio state together."""
    with patch.object(ubus_client, "_call", new_callable=AsyncMock) as mock_call:
        result = await ubus_client.set_wireless_network_enabled(
            "main",
            "radio0",
            enabled,
            disable_radio=disable_radio,
        )

    assert result is True
    assert mock_call.await_args_list[-2:] == [
        call("uci", "commit", {"config": "wireless"}),
        call("file", "exec", {"command": "/bin/sh", "params": ["-c", "wifi reload"]}),
    ]
    assert (
        call(
            "uci",
            "set",
            {
                "config": "wireless",
                "section": "main",
                "values": {"disabled": "0" if enabled else "1"},
            },
        )
        in mock_call.await_args_list
    )
    assert (
        call(
            "uci",
            "set",
            {
                "config": "wireless",
                "section": "radio0",
                "values": {"disabled": radio_state},
            },
        )
        in mock_call.await_args_list
    )


@pytest.mark.asyncio
async def test_ubus_reverts_partial_wireless_transaction(
    ubus_client: UbusClient,
) -> None:
    """Discard staged UCI changes when a pre-commit operation fails."""
    calls = []

    async def call_side_effect(object_name, method, params=None, *args, **kwargs):
        calls.append(call(object_name, method, params))
        if object_name == "uci" and method == "set" and params["section"] == "main":
            raise UbusError("set failed")
        return {}

    with patch.object(
        ubus_client,
        "_call",
        new_callable=AsyncMock,
        side_effect=call_side_effect,
    ):
        result = await ubus_client.set_wireless_network_enabled(
            "main",
            "radio0",
            True,
            disable_radio=False,
        )

    assert result is False
    assert call("uci", "revert", {"config": "wireless"}) in calls
    assert call("uci", "commit", {"config": "wireless"}) not in calls


@pytest.mark.asyncio
async def test_ubus_does_not_revert_after_successful_commit(
    ubus_client: UbusClient,
) -> None:
    """Do not undo committed state when only the wireless notification fails."""
    calls = []

    async def call_side_effect(object_name, method, params=None, *args, **kwargs):
        calls.append(call(object_name, method, params))
        if object_name == "network.wireless" and method == "notify":
            raise UbusError("notify failed")
        return {}

    with patch.object(
        ubus_client,
        "_call",
        new_callable=AsyncMock,
        side_effect=call_side_effect,
    ):
        result = await ubus_client.set_wireless_network_enabled(
            "main",
            "radio0",
            False,
            disable_radio=True,
        )

    assert result is True
    assert call("uci", "commit", {"config": "wireless"}) in calls
    assert call("uci", "revert", {"config": "wireless"}) not in calls


@pytest.mark.asyncio
async def test_ubus_get_connected_devices_from_wireless_interfaces(
    ubus_client: UbusClient,
):
    """Test that get_connected_devices uses get_wireless_interfaces to discover and poll interfaces."""
    ubus_client._session_id = "test_token"
    ubus_client._connected = True
    ubus_client.packages.wireless = True
    ubus_client.trust_bridge_fdb = False
    ubus_client._list_objects = AsyncMock(return_value=["hostapd.wlan0"])

    from custom_components.openwrt.api.base import WirelessInterface

    mock_ifaces = [
        WirelessInterface(name="wlan0", ssid="TestSSID", band="2.4 GHz"),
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
            if object_name == "iwinfo" and method == "assoclist":
                device = params.get("device") if params else None
                if device == "wlan0":
                    return {
                        "results": [
                            {"mac": "AA:BB:CC:DD:EE:FF", "signal": -50, "noise": -95}
                        ]
                    }
            if object_name == "hostapd.wlan0" and method == "get_clients":
                return {
                    "clients": {
                        "AA:BB:CC:DD:EE:FF": {
                            "bytes": {"rx": 100, "tx": 200},
                            "rx_rate": 12010,
                            "tx_rate": 8660,
                        }
                    }
                }
            return {}

        mock_call.side_effect = call_side_effect

        devices = await ubus_client.get_connected_devices()
        assert len(devices) == 1
        dev = devices[0]
        assert dev.mac == "aa:bb:cc:dd:ee:ff"
        assert dev.is_wireless is True
        assert dev.interface == "wlan0"
        assert dev.rx_bytes == 100
        assert dev.tx_bytes == 200
        assert dev.rx_rate == 1201000
        assert dev.tx_rate == 866000


@pytest.mark.asyncio
async def test_ubus_kick_device(ubus_client: UbusClient):
    """Test that kick_device calls del_client on hostapd.<interface> via direct ubus call."""
    ubus_client._session_id = "test_token"
    ubus_client._connected = True

    with patch.object(
        ubus_client, "_call", new_callable=AsyncMock, return_value={}
    ) as mock_call:
        success = await ubus_client.kick_device("00:11:22:33:44:55", "wlan0")
        assert success is True
        mock_call.assert_called_once_with(
            "hostapd.wlan0",
            "del_client",
            {
                "addr": "00:11:22:33:44:55",
                "reason": 5,
                "deauth": True,
                "ban_time": 60000,
            },
        )


@pytest.mark.asyncio
async def test_ubus_get_ip_neighbors_filters_ipv6_link_local(ubus_client: UbusClient):
    """Test that get_ip_neighbors in Ubus filters out IPv6 link-local addresses."""
    ubus_client._session_id = "test_token"
    ubus_client._connected = True

    ubus_status_mock = {
        "br-lan": {
            "neighbors": [
                {
                    "address": "192.168.1.5",
                    "lladdr": "00:11:22:33:44:55",
                    "state": "REACHABLE",
                },
                {"address": "fe80::1", "lladdr": "aa:bb:cc:dd:ee:ff", "state": "STALE"},
                {
                    "address": "2001:db8::1",
                    "lladdr": "00:11:22:33:44:56",
                    "state": "REACHABLE",
                },
            ]
        }
    }

    ip_neigh_mock_output = (
        "192.168.1.5 dev br-lan lladdr 00:11:22:33:44:55 REACHABLE\n"
        "2001:db8::1 dev br-lan lladdr 00:11:22:33:44:56 REACHABLE\n"
        "fe80::1 dev br-lan lladdr aa:bb:cc:dd:ee:ff STALE\n"
    )

    with (
        patch.object(
            ubus_client, "_call", new_callable=AsyncMock, return_value=ubus_status_mock
        ),
        patch.object(
            ubus_client,
            "execute_command",
            new_callable=AsyncMock,
            return_value=ip_neigh_mock_output,
        ),
    ):
        neighbors = await ubus_client.get_ip_neighbors()

        assert len(neighbors) == 2
        ips = {n.ip for n in neighbors}
        assert "192.168.1.5" in ips
        assert "2001:db8::1" in ips
        assert "fe80::1" not in ips


@pytest.mark.asyncio
async def test_ubus_call_session_expiry_jsonrpc_32002(ubus_client: UbusClient):
    """Test session expiry handling when ubus returns a JSON-RPC -32002 error."""
    from custom_components.openwrt.api.ubus import UbusPermissionError

    ubus_client._session_id = "expired_token"
    ubus_client.session = MagicMock()

    expired_resp = MockResponse(
        200,
        {
            "jsonrpc": "2.0",
            "id": 2,
            "error": {"code": -32002, "message": "Access denied"},
        },
    )
    success_resp = MockResponse(
        200,
        {
            "jsonrpc": "2.0",
            "id": 2,
            "result": [0, {"status": "ok"}],
        },
    )

    ubus_client.session.post = MagicMock(side_effect=[expired_resp, success_resp])

    with (
        patch.object(ubus_client, "connect", new_callable=AsyncMock) as mock_connect,
        patch.object(
            ubus_client, "_is_session_valid", new_callable=AsyncMock, return_value=False
        ),
    ):

        def connect_side_effect():
            ubus_client._session_id = "new_token"

        mock_connect.side_effect = connect_side_effect

        result = await ubus_client._call("system", "board")
        assert result == {"status": "ok"}
        assert mock_connect.call_count == 1

    # Now test when second call after connect also fails with -32002
    ubus_client._session_id = "expired_token"
    ubus_client.session.post = MagicMock(side_effect=[expired_resp, expired_resp])

    with (
        patch.object(ubus_client, "connect", new_callable=AsyncMock) as mock_connect,
        patch.object(
            ubus_client, "_is_session_valid", new_callable=AsyncMock, return_value=False
        ),
        pytest.raises(UbusPermissionError) as exc_info,
    ):
        await ubus_client._call("system", "board")

    assert "Access denied to ubus" in str(exc_info.value)


@pytest.mark.asyncio
async def test_set_firewall_rule_enabled_propagates_ubus_error(ubus_client: UbusClient):
    """Test set_firewall_rule_enabled propagates UbusError when _call fails."""
    from custom_components.openwrt.api.ubus import UbusError

    with patch.object(
        ubus_client, "_call", new_callable=AsyncMock, side_effect=UbusError("UCI error")
    ):
        with pytest.raises(UbusError):
            await ubus_client.set_firewall_rule_enabled("rule_1", True)


@pytest.mark.asyncio
async def test_set_firewall_rule_enabled_reload_failure(ubus_client: UbusClient):
    """Test set_firewall_rule_enabled raises UbusError when firewall reload fails."""
    from custom_components.openwrt.api.ubus import UbusError

    with (
        patch.object(ubus_client, "_call", new_callable=AsyncMock, return_value={}),
        patch.object(
            ubus_client,
            "execute_command",
            new_callable=AsyncMock,
            return_value="RC=1",
        ),
        pytest.raises(UbusError) as exc_info,
    ):
        await ubus_client.set_firewall_rule_enabled("rule_1", True)

    assert "firewall reload failed" in str(exc_info.value)
