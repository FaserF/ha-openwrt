"""Test the OpenWrt LuCI RPC API client."""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import pytest

from custom_components.openwrt.api.luci_rpc import (
    LuciRpcAuthError,
    LuciRpcClient,
    LuciRpcConnectionError,
    LuciRpcError,
)
from custom_components.openwrt.api.provisioning import build_provision_script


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
async def test_luci_connect_success(luci_client: LuciRpcClient):
    """Test successful connection and login."""
    mock_post = MagicMock()
    luci_client.session.post = mock_post
    # LuCI returns the token as result directly
    mock_post.return_value = MockResponse(
        200,
        {"id": 1, "result": "luci_test_token"},
    )

    await luci_client.connect()

    assert luci_client.connected is True
    assert luci_client._auth_token == "luci_test_token"


@pytest.mark.asyncio
async def test_luci_connect_auth_error(luci_client: LuciRpcClient):
    """Test auth error handling."""
    mock_post = MagicMock()
    luci_client.session.post = mock_post
    # What LuCI answers to a wrong password
    mock_post.return_value = MockResponse(
        200,
        {"id": 1, "result": None, "error": None},
    )

    with pytest.raises(LuciRpcAuthError):
        await luci_client.connect()


# What LuCI answers to any login while rpcd is stopped
_RPCD_DOWN = {
    "id": 1,
    "result": None,
    "error": {
        "message": "Invalid params.",
        "data": "/usr/lib/lua/luci/controller/rpc.lua:71: attempt to index field 'sauth' (a boolean value)",
        "code": -32602,
    },
}


@pytest.mark.asyncio
async def test_luci_connect_rpcd_down_is_not_auth_error(luci_client: LuciRpcClient):
    """While rpcd restarts, the login fails without the password being wrong."""
    luci_client.session.post = MagicMock(return_value=MockResponse(200, _RPCD_DOWN))

    with pytest.raises(LuciRpcError) as err:
        await luci_client.connect()
    assert not isinstance(err.value, LuciRpcAuthError)


@pytest.mark.asyncio
async def test_luci_call_rpcd_down_is_not_auth_error(luci_client: LuciRpcClient):
    """A call answers 403 while rpcd is stopped, and logging in again fails too."""

    def _post(url, json=None, **_kwargs):
        if url.endswith("/rpc/auth"):
            return MockResponse(200, _RPCD_DOWN)
        return MockResponse(403, {}, {"Content-Type": "text/html"})

    luci_client._auth_token = "token"
    luci_client.session.post = MagicMock(side_effect=_post)

    with pytest.raises(LuciRpcError) as err:
        await luci_client._rpc_call("sys", "hostname")
    assert not isinstance(err.value, LuciRpcAuthError)


@pytest.mark.asyncio
async def test_luci_connect_uhttpd_down_is_connection_error(
    luci_client: LuciRpcClient,
):
    """With uhttpd stopped the connection is refused."""
    luci_client.session.post = MagicMock(
        side_effect=aiohttp.ClientConnectorError(
            MagicMock(), ConnectionRefusedError(111, "Connection refused")
        )
    )

    with pytest.raises(LuciRpcConnectionError):
        await luci_client.connect()


@pytest.mark.asyncio
async def test_luci_get_device_info(luci_client: LuciRpcClient):
    """Test fetching device info."""
    luci_client._auth_token = "luci_test_token"
    with patch.object(luci_client, "_rpc_call", new_callable=AsyncMock) as mock_call:

        def call_side_effect(*args, **kwargs):
            method = args[1]
            if method == "hostname":
                return "LuCI-Router"
            if method == "exec":
                cmd = args[2][0]
                if "openwrt_release" in cmd:
                    return "DISTRIB_RELEASE='25.12'\nDISTRIB_REVISION='luci-r3'\nDISTRIB_ARCH='arm/v8'\nDISTRIB_TARGET='arm/v8'"
            return ""

        mock_call.side_effect = call_side_effect

        info = await luci_client.get_device_info()
        assert info.hostname == "LuCI-Router"
        assert info.release_version == "25.12"
        assert info.architecture == "arm/v8"


@pytest.mark.asyncio
async def test_disabled_radio_remains_discoverable_from_uci(
    luci_client: LuciRpcClient,
) -> None:
    """Keep a configured radio controllable when runtime interfaces disappear."""
    luci_client.packages.wireless = True

    async def execute(command: str) -> str:
        if "network.wireless status" in command:
            return (
                '{"radio0":{"up":false,"disabled":true,'
                '"config":{"hwmode":"11g"},"interfaces":[]}}'
            )
        if command == "uci export wireless":
            return """package wireless

config wifi-device 'radio0'
\toption type 'mac80211'
\toption band '2g'
\toption htmode 'HE40'
\toption disabled '1'

config wifi-iface 'default_radio0'
\toption device 'radio0'
\toption mode 'ap'
\toption ssid 'Test WiFi'
\toption encryption 'psk2'
"""
        if "iwinfo devices" in command:
            return '{"devices":[]}'
        return ""

    with patch.object(
        luci_client,
        "execute_command",
        new_callable=AsyncMock,
        side_effect=execute,
    ):
        interfaces = await luci_client.get_wireless_interfaces()

    assert len(interfaces) == 1
    assert interfaces[0].section == "default_radio0"
    assert interfaces[0].radio == "radio0"
    assert interfaces[0].ssid == "Test WiFi"
    assert interfaces[0].interface_enabled is True
    assert interfaces[0].radio_enabled is False
    assert interfaces[0].enabled is False
    assert interfaces[0].band == "2.4 GHz"
    assert interfaces[0].htmode == "HE40"


@pytest.mark.asyncio
async def test_luci_wireless_htmode_and_hwmode(luci_client: LuciRpcClient) -> None:
    """Read HT and hardware mode from iwinfo, falling back to the UCI radio."""
    luci_client.packages.wireless = True

    async def execute(command: str) -> str:
        if "network.wireless status" in command:
            return (
                '{"radio0":{"up":true,"config":{"band":"2g","htmode":"HE40"},'
                '"interfaces":[{"section":"main","ifname":"phy0-ap0",'
                '"config":{"ssid":"Main"}}]},'
                '"radio1":{"up":true,"config":{"band":"5g","htmode":"HE80"},'
                '"interfaces":[{"section":"main5","ifname":"phy1-ap0",'
                '"config":{"ssid":"Main"}}]}}'
            )
        if "iwinfo devices" in command:
            return '{"devices":["phy0-ap0","phy1-ap0"]}'
        if "iwinfo info" in command and "phy0-ap0" in command:
            return (
                '{"ssid":"Main","bssid":"00:11:22:33:44:55","channel":1,'
                '"hwmodes":["b","g","n","ax"],"hwmodes_text":"802.11b/g/n/ax",'
                '"hwmode":"ax","htmode":"HE20"}'
            )
        if "iwinfo info" in command and "phy1-ap0" in command:
            return '{"ssid":"Main","bssid":"00:11:22:33:44:66","channel":36}'
        return ""

    with patch.object(
        luci_client,
        "execute_command",
        new_callable=AsyncMock,
        side_effect=execute,
    ):
        interfaces = await luci_client.get_wireless_interfaces()

    wifi2g = next(wifi for wifi in interfaces if wifi.section == "main")
    assert wifi2g.htmode == "HE20"
    assert wifi2g.hwmode == "ax"
    wifi5g = next(wifi for wifi in interfaces if wifi.section == "main5")
    assert wifi5g.htmode == "HE80"
    assert wifi5g.hwmode == ""


@pytest.mark.asyncio
async def test_luci_get_sqm_status(luci_client: LuciRpcClient):
    """Test fetching SQM status via LuCI RPC."""
    luci_client._auth_token = "luci_test_token"
    with patch.object(luci_client, "_rpc_call", new_callable=AsyncMock) as mock_call:
        mock_call.return_value = {
            "eth0": {
                ".type": "queue",
                ".name": "eth0",
                "enabled": "1",
                "interface": "wan",
                "download": "100000",
                "upload": "50000",
                "qdisc": "fq_codel",
                "script": "simple.qos",
            },
        }

        status = await luci_client.get_sqm_status()
        assert len(status) == 1
        assert status[0].section_id == "eth0"
        assert status[0].enabled is True
        assert status[0].download == 100000


@pytest.mark.asyncio
async def test_luci_set_sqm_config(luci_client: LuciRpcClient):
    """Test setting SQM config via LuCI RPC."""
    luci_client._auth_token = "luci_test_token"
    with patch.object(luci_client, "_rpc_call", new_callable=AsyncMock) as mock_call:
        await luci_client.set_sqm_config("eth0", enabled=False, download=200000)

        # Check if calls were made
        assert mock_call.call_count >= 3

        # Check if enabled was set
        mock_call.assert_any_call("uci", "set", ["sqm", "eth0", "enabled", "0"])
        # Check if download was set
        mock_call.assert_any_call("uci", "set", ["sqm", "eth0", "download", "200000"])
        # Check commit
        mock_call.assert_any_call("uci", "commit", ["sqm"])


@pytest.mark.asyncio
async def test_luci_provision_user(luci_client: LuciRpcClient):
    """Test user provisioning via LuCI RPC."""
    luci_client._auth_token = "luci_test_token"
    with patch.object(
        luci_client,
        "execute_command",
        new_callable=AsyncMock,
    ) as mock_exec:
        mock_exec.return_value = "LOG: Provisioning SUCCESS"

        result = await luci_client.provision_user("homeassistant", "new-password")

        # provision_user returns (success: bool, error: str | None)
        success, error = result
        assert success is True
        assert error is None
        script = mock_exec.call_args[0][0]
        assert script == build_provision_script("homeassistant", "new-password")
        assert '$UCI set rpcd."$SECTION"=login' in script
        assert '$UCI set rpcd."$SECTION".password="\\$p\\$$USER"' in script
        assert "/etc/init.d/rpcd restart" in script


@pytest.mark.asyncio
async def test_luci_check_permissions(luci_client: LuciRpcClient):
    """Test checking permissions via LuCI RPC."""
    luci_client._auth_token = "luci_test_token"
    with (
        patch.object(luci_client, "_rpc_call", new_callable=AsyncMock) as mock_call,
        patch.object(
            luci_client,
            "execute_command",
            new_callable=AsyncMock,
        ) as mock_exec,
    ):
        # Mock responses for UCI permission probes
        mock_call.return_value = {"values": {"something": "here"}}
        mock_exec.return_value = "ls\noutput"

        perms = await luci_client.check_permissions()
        assert perms.read_system is True
        assert perms.read_network is True
        assert perms.read_firewall is True
        assert perms.write_services is True


@pytest.mark.asyncio
async def test_luci_get_firewall_rules_anonymous(luci_client: LuciRpcClient):
    """Test fetching firewall rules with anonymous sections via LuCI RPC."""
    luci_client._auth_token = "luci_test_token"
    with patch.object(luci_client, "_rpc_call", new_callable=AsyncMock) as mock_call:
        mock_call.return_value = {
            "cfg012345": {
                ".type": "rule",
                "name": "Allow-DHCP-Renew",
                "enabled": "1",
                "src": "wan",
                "dest": "lan",
                "target": "ACCEPT",
            },
            "cfg067890": {
                ".type": "rule",
                "enabled": "0",
                "src": "lan",
                "dest": "wan",
                "target": "REJECT",
            },
        }

        rules = await luci_client.get_firewall_rules()
        assert len(rules) == 2

        assert rules[0].section_id == "@rule[0]"
        assert rules[0].name == "Allow-DHCP-Renew"
        assert rules[0].enabled is True

        assert rules[1].section_id == "@rule[1]"
        assert rules[1].name == "@rule[1]"
        assert rules[1].enabled is False
