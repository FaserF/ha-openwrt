"""Test the OpenWrt LuCI RPC API client."""

import asyncio
import logging
import traceback
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import pytest
from aiohttp.client_reqrep import RequestInfo
from multidict import CIMultiDict, CIMultiDictProxy
from yarl import URL

from custom_components.openwrt.api.luci_rpc import (
    LuciRpcAuthError,
    LuciRpcClient,
    LuciRpcError,
    LuciRpcTimeoutError,
)


@pytest.fixture
@pytest.fixture
def luci_client() -> LuciRpcClient:
    """Fixture for LuCI RPC client."""
    return LuciRpcClient(
        MagicMock(),
        MagicMock(),
        host="192.168.1.1",
        username="root",
        password="password",
    )


class MockResponse:
    def __init__(self, status, json_data, headers=None):
        self.status = status
        self._json_data = json_data
        self.headers = headers or {"Content-Type": "application/json"}

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        pass

    def raise_for_status(self):
        pass

    async def json(self):
        return self._json_data


class _YieldingResponse(MockResponse):
    """Response that yields on entry, so parallel calls genuinely interleave."""

    async def __aenter__(self):
        await asyncio.sleep(0)
        return self


def _fake_router(valid_token: str, logins: list[str]):
    """Return a session.post side effect: rpc calls need valid_token, auth logs in."""

    def _post(url, json=None, **_kwargs):
        if url.endswith("/rpc/auth"):
            logins.append(valid_token)
            return _YieldingResponse(200, {"id": 1, "result": valid_token})
        if url.endswith(f"?auth={valid_token}"):
            return _YieldingResponse(200, {"id": 1, "result": "ok"})
        return _YieldingResponse(403, {})

    return _post


@pytest.mark.asyncio
async def test_luci_get_connected_devices_fdb(luci_client: LuciRpcClient):
    """Test get_connected_devices parses FDB age properly in LuCI RPC."""
    luci_client._auth_token = "luci_test_token"
    luci_client._get_wireless_mapping = AsyncMock()
    luci_client._rpc_call = AsyncMock(return_value=None)
    luci_client.trust_bridge_fdb = True
    luci_client.trust_stale_arp = False

    with patch.object(
        luci_client, "execute_command", new_callable=AsyncMock
    ) as mock_exec:

        def exec_side_effect(command: str) -> str:
            if "cat /tmp/dhcp.leases" in command:
                return (
                    "1611234567 00:11:22:33:44:55 192.168.1.5 host1 *\n"
                    "1611234567 aa:bb:cc:dd:ee:ff 192.168.1.6 host2 *\n"
                )
            if "cat /proc/net/arp" in command:
                return ""
            if "ip neigh show" in command:
                return (
                    "192.168.1.5 dev br-lan lladdr 00:11:22:33:44:55 REACHABLE\n"
                    "192.168.1.6 dev br-lan lladdr aa:bb:cc:dd:ee:ff STALE\n"
                )
            if "ubus call network.device status" in command:
                return '{"br-lan": {"up": true}}'
            if "ubus call network.device fdb" in command:
                return (
                    "["
                    '  {"mac": "00:11:22:33:44:55", "port": "lan1", "age": 10},'
                    '  {"mac": "aa:bb:cc:dd:ee:ff", "port": "lan2", "age": 120}'
                    "]"
                )
            return ""

        mock_exec.side_effect = exec_side_effect

        devices = await luci_client.get_connected_devices()
        assert len(devices) == 2

        dev1 = next(d for d in devices if d.mac == "00:11:22:33:44:55")
        assert dev1.connected is True
        assert dev1.fdb_age == 10
        assert dev1.port == "lan1"

        dev2 = next(d for d in devices if d.mac == "aa:bb:cc:dd:ee:ff")
        assert dev2.connected is False
        assert dev2.fdb_age == 120
        assert dev2.port == "lan2"


@pytest.mark.asyncio
async def test_luci_kick_device(luci_client: LuciRpcClient):
    """Test that kick_device calls del_client via direct ubus call over LuCI RPC."""
    luci_client._auth_token = "luci_test_token"

    with patch.object(
        luci_client, "_rpc_call", new_callable=AsyncMock, return_value={}
    ) as mock_call:
        success = await luci_client.kick_device("00:11:22:33:44:55", "wlan0")
        assert success is True
        mock_call.assert_called_once_with(
            "ubus",
            "call",
            [
                "hostapd.wlan0",
                "del_client",
                {
                    "addr": "00:11:22:33:44:55",
                    "reason": 5,
                    "deauth": True,
                    "ban_time": 60000,
                },
            ],
        )


@pytest.mark.asyncio
async def test_luci_get_connected_devices_iwinfo_rates(
    luci_client: LuciRpcClient,
):
    """Test LuCI RPC client parses rates and noise correctly from JSON iwinfo and hostapd fallback."""
    luci_client._auth_token = "luci_test_token"
    luci_client._get_wireless_mapping = AsyncMock()
    luci_client._rpc_call = AsyncMock(return_value=None)
    luci_client.packages.wireless = True

    with patch.object(
        luci_client, "execute_command", new_callable=AsyncMock
    ) as mock_exec:

        def exec_side_effect(command: str) -> str:
            if "cat /proc/net/arp" in command:
                return ""
            if "iwinfo" in command:
                if "assoclist" in command:
                    return '{"results": [{"mac": "aa:bb:cc:dd:ee:ff", "signal": -50, "noise": -95, "rx": {"rate": 120100}, "tx": {"rate": 86600}}]}'
                return "wlan0"
            if "ubus list 'hostapd.*'" in command:
                return 'hostapd.wlan0 {"clients": {"aa:bb:cc:dd:ee:ff": {"signal": -50, "bytes": {"rx": 123, "tx": 456}, "rx_rate": 24020, "tx_rate": 18010}}}'
            return ""

        mock_exec.side_effect = exec_side_effect

        devices = await luci_client.get_connected_devices()
        assert len(devices) == 1
        dev = devices[0]
        assert dev.mac == "aa:bb:cc:dd:ee:ff"
        assert dev.is_wireless is True
        assert dev.signal == -50
        assert dev.noise == -95
        assert dev.rx_rate == 120100  # From iwinfo (precedence over hostapd fallback)
        assert dev.tx_rate == 86600
        assert dev.rx_bytes == 123  # From hostapd fallback
        assert dev.tx_bytes == 456


@pytest.mark.asyncio
async def test_luci_get_connected_devices_iwinfo_fallback_rates(
    luci_client: LuciRpcClient,
):
    """Test that fallback interface names from hostapd are queried via iwinfo assoclist if iwinfo CLI does not report them."""
    luci_client._auth_token = "luci_test_token"
    luci_client._get_wireless_mapping = AsyncMock()
    luci_client._rpc_call = AsyncMock(return_value=None)
    luci_client.packages.wireless = True

    with patch.object(
        luci_client, "execute_command", new_callable=AsyncMock
    ) as mock_exec:

        def exec_side_effect(command: str) -> str:
            if "cat /proc/net/arp" in command:
                return ""
            if "iwinfo 2>/dev/null" in command:
                return ""  # iwinfo CLI returns nothing
            if "ubus call iwinfo assoclist" in command and "phy0-ap0" in command:
                return '{"results": [{"mac": "11:22:33:44:55:66", "signal": -45, "noise": -90, "rx": {"rate": 240200}, "tx": {"rate": 180100}}]}'
            if "ubus list 'hostapd.*'" in command:
                return 'hostapd.phy0-ap0 {"clients": {"11:22:33:44:55:66": {"signal": -45, "bytes": {"rx": 1000, "tx": 2000}}}}'
            return ""

        mock_exec.side_effect = exec_side_effect

        devices = await luci_client.get_connected_devices()
        assert len(devices) == 1
        dev = devices[0]
        assert dev.mac == "11:22:33:44:55:66"
        assert dev.is_wireless is True
        assert dev.interface == "phy0-ap0"
        assert dev.rx_rate == 240200
        assert dev.tx_rate == 180100
        assert dev.rx_bytes == 1000
        assert dev.tx_bytes == 2000


@pytest.mark.asyncio
async def test_luci_get_network_interfaces_stats(luci_client: LuciRpcClient):
    """Test fetching network interfaces and enriching logical interfaces with stats via LuCI RPC."""
    luci_client._auth_token = "luci_test_token"

    with patch.object(
        luci_client, "execute_command", new_callable=AsyncMock
    ) as mock_exec:

        def exec_side_effect(command: str) -> str:
            if "ubus call network.interface dump" in command:
                return (
                    '{"interface": ['
                    '  {"interface": "lan", "up": true, "proto": "static", "l3_device": "br-lan", "uptime": 3600, "ipv4-address": [{"address": "192.168.1.1"}], "ipv6-address": [], "ipv6-prefix": [{"address": "2001:db8:abcd::", "mask": 56}], "ipv6-prefix-assignment": [{"address": "2001:db8::", "mask": 64, "preferred": 50705, "valid": 50705, "local-address": {"address": "2001:db8::1", "mask": 64}}, {"address": "fd12:3456:789a::", "mask": 64, "local-address": {"address": "fd12:3456:789a::1", "mask": 64}}]},'
                    '  {"interface": "wan", "up": true, "proto": "dhcp", "l3_device": "eth2", "uptime": 1800}'
                    "]}"
                )
            if "ubus call network.device status" in command:
                return (
                    '{"br-lan": {"up": true, "link": true, "speed": 1000, "macaddr": "00:11:22:33:44:55", "statistics": {"rx_bytes": 1048576, "tx_bytes": 2097152, "rx_packets": 100, "tx_packets": 200}},'
                    ' "eth2": {"up": true, "link": true, "speed": 1000, "macaddr": "00:11:22:33:44:56", "statistics": {"rx_bytes": 5242880, "tx_bytes": 10485760, "rx_packets": 500, "tx_packets": 1000}},'
                    ' "eth3": {"up": false, "link": false, "speed": 0, "macaddr": "00:11:22:33:44:57", "statistics": {"rx_bytes": 0, "tx_bytes": 0}}}'
                )
            return ""

        mock_exec.side_effect = exec_side_effect

        ifaces = await luci_client.get_network_interfaces()
        assert len(ifaces) == 3

        lan = next(i for i in ifaces if i.name == "lan")
        assert lan.device == "br-lan"
        assert lan.rx_bytes == 1048576
        assert lan.tx_bytes == 2097152
        assert lan.rx_packets == 100
        assert lan.tx_packets == 200
        assert lan.ipv6_address == "2001:db8::1"
        assert len(lan.ipv6_prefix_assignment) == 2
        assert lan.ipv6_prefix == ["2001:db8:abcd::/56"]

        wan = next(i for i in ifaces if i.name == "wan")
        assert wan.device == "eth2"
        assert wan.rx_bytes == 5242880
        assert wan.tx_bytes == 10485760

        eth3 = next(i for i in ifaces if i.name == "eth3")
        assert eth3.device == "eth3"
        assert eth3.rx_bytes == 0


@pytest.mark.asyncio
async def test_luci_expired_token_parallel_calls_log_in_once(
    luci_client: LuciRpcClient,
):
    """Every in-flight call 403s together on expiry; only one may log in again."""
    logins: list[str] = []
    luci_client._auth_token = "expired"
    luci_client.session.post = MagicMock(side_effect=_fake_router("fresh", logins))

    results = await asyncio.gather(
        *(luci_client._rpc_call("sys", "hostname") for _ in range(10))
    )

    assert results == ["ok"] * 10
    assert len(logins) == 1
    assert luci_client._auth_token == "fresh"


@pytest.mark.asyncio
async def test_luci_expired_token_single_call_logs_in_and_retries(
    luci_client: LuciRpcClient,
):
    """A lone call with an expired token must log in again, not fail."""
    logins: list[str] = []
    luci_client._auth_token = "expired"
    luci_client.session.post = MagicMock(side_effect=_fake_router("fresh", logins))

    assert await luci_client._rpc_call("sys", "hostname") == "ok"
    assert len(logins) == 1


@pytest.mark.asyncio
async def test_luci_403_without_token_logs_in_and_retries(
    luci_client: LuciRpcClient,
):
    """A call sent with no token (e.g. mid-login elsewhere) retries after login."""
    logins: list[str] = []
    luci_client.session.post = MagicMock(side_effect=_fake_router("fresh", logins))

    assert await luci_client._rpc_call("sys", "hostname") == "ok"
    assert len(logins) == 1


@pytest.mark.asyncio
async def test_luci_failed_relogin_lets_the_next_caller_try(
    luci_client: LuciRpcClient,
):
    """If the first re-login fails, a waiting call logs in itself instead of
    retrying with no token."""
    attempts: list[int] = []

    def _post(url, json=None, **_kwargs):
        if url.endswith("/rpc/auth"):
            attempts.append(1)
            if len(attempts) == 1:
                return _YieldingResponse(200, {"id": 1, "result": None})
            return _YieldingResponse(200, {"id": 1, "result": "fresh"})
        if url.endswith("?auth=fresh"):
            return _YieldingResponse(200, {"id": 1, "result": "ok"})
        return _YieldingResponse(403, {})

    luci_client._auth_token = "expired"
    luci_client.session.post = MagicMock(side_effect=_post)

    results = await asyncio.gather(
        luci_client._rpc_call("sys", "hostname"),
        luci_client._rpc_call("sys", "hostname"),
        return_exceptions=True,
    )

    assert isinstance(results[0], LuciRpcAuthError)
    assert results[1] == "ok"
    assert len(attempts) == 2


@pytest.mark.asyncio
async def test_luci_http_error_hides_session_token(
    luci_client: LuciRpcClient, caplog: pytest.LogCaptureFixture
):
    """aiohttp puts the URL, and so the ?auth= token, in its error text."""

    def _post(url, json=None, **_kwargs):
        request_info = RequestInfo(URL(url), "POST", CIMultiDictProxy(CIMultiDict()))
        raise aiohttp.ClientResponseError(request_info, (), status=500)

    luci_client._auth_token = "secret-session-token"
    luci_client.session.post = MagicMock(side_effect=_post)
    luci_client.disconnect = AsyncMock()
    caplog.set_level(logging.DEBUG, logger="custom_components.openwrt")

    with pytest.raises(LuciRpcError) as exc_info:
        await luci_client._rpc_call("sys", "hostname")

    assert "500" in str(exc_info.value)
    assert "retrying after session reset" in caplog.text
    assert "secret-session-token" not in caplog.text
    assert "secret-session-token" not in str(exc_info.value)
    assert exc_info.value.__cause__ is None


@pytest.mark.asyncio
async def test_luci_connection_timeout_hides_session_token(
    luci_client: LuciRpcClient,
):
    """aiohttp's connection timeout names the URL too, and is a TimeoutError."""

    def _post(url, json=None, **_kwargs):
        raise aiohttp.ConnectionTimeoutError(f"Connection timeout to host {url}")

    luci_client._auth_token = "secret-session-token"
    luci_client.session.post = MagicMock(side_effect=_post)

    with pytest.raises(LuciRpcTimeoutError) as exc_info:
        await luci_client._rpc_call("sys", "hostname")

    assert "secret-session-token" not in "".join(
        traceback.format_exception(exc_info.value)
    )
