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
async def test_ubus_connect_success(ubus_client: UbusClient):
    """Test successful connection and login."""
    # No forced-HTTPS redirect: endpoint probe sees a plain 200, stays http.
    ubus_client.session.get = MagicMock(return_value=MockResponse(200, {}))
    mock_post = MagicMock()
    ubus_client.session.post = mock_post
    mock_post.return_value = MockResponse(
        200,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "result": [0, {"ubus_rpc_session": "test_token"}],
        },
    )

    await ubus_client.connect()

    assert ubus_client.connected is True
    assert ubus_client._session_id == "test_token"


@pytest.mark.asyncio
async def test_ubus_connect_auth_error(ubus_client: UbusClient):
    """Test auth error handling."""
    ubus_client.session.get = MagicMock(return_value=MockResponse(200, {}))
    mock_post = MagicMock()
    ubus_client.session.post = mock_post
    mock_post.return_value = MockResponse(
        200,
        # What rpcd answers to a wrong password
        {"jsonrpc": "2.0", "id": 1, "result": [6]},
    )

    from custom_components.openwrt.api.ubus import UbusAuthError

    with pytest.raises(UbusAuthError):
        await ubus_client.connect()


@pytest.mark.asyncio
async def test_ubus_connect_rpcd_down_is_not_auth_error(ubus_client: UbusClient):
    """While rpcd restarts, the login fails without the password being wrong."""
    ubus_client.session.get = MagicMock(return_value=MockResponse(200, {}))
    ubus_client.session.post = MagicMock(
        return_value=MockResponse(
            200,
            {
                "jsonrpc": "2.0",
                "id": 1,
                "error": {"code": -32000, "message": "Object not found"},
            },
        )
    )

    from custom_components.openwrt.api.ubus import UbusAuthError, UbusError

    with pytest.raises(UbusError) as err:
        await ubus_client.connect()
    assert not isinstance(err.value, UbusAuthError)


@pytest.mark.asyncio
async def test_ubus_connect_upgrades_on_https_redirect(ubus_client: UbusClient):
    """A forced-HTTPS redirect upgrades scheme/port before login (no cleartext)."""
    ubus_client.session.get = MagicMock(
        return_value=MockResponse(
            307, {}, {"Location": "https://192.168.1.1:8443/ubus"}
        )
    )
    mock_post = MagicMock(
        return_value=MockResponse(
            200,
            {
                "jsonrpc": "2.0",
                "id": 1,
                "result": [0, {"ubus_rpc_session": "test_token"}],
            },
        )
    )
    ubus_client.session.post = mock_post

    await ubus_client.connect()

    assert ubus_client.use_ssl is True
    assert ubus_client.port == 8443
    assert ubus_client._base_url == "https://192.168.1.1:8443/ubus"
    # login POST went to the upgraded https URL, not the original http one
    assert mock_post.call_args.args[0] == "https://192.168.1.1:8443/ubus"


@pytest.mark.asyncio
async def test_ubus_upgrade_preserves_ipv6_brackets(ubus_client: UbusClient):
    """An IPv6 redirect target keeps its brackets so _base_url stays valid."""
    ubus_client.session.get = MagicMock(
        return_value=MockResponse(307, {}, {"Location": "https://[fd00::1]:8443/ubus"})
    )
    ubus_client.session.post = MagicMock(
        return_value=MockResponse(
            200,
            {"jsonrpc": "2.0", "id": 1, "result": [0, {"ubus_rpc_session": "t"}]},
        )
    )

    await ubus_client.connect()

    assert ubus_client.host == "[fd00::1]"
    assert ubus_client._base_url == "https://[fd00::1]:8443/ubus"


@pytest.mark.asyncio
async def test_ubus_probe_skipped_when_ssl_configured(ubus_client: UbusClient):
    """When the entry is already SSL, no redirect probe GET is issued."""
    ubus_client.use_ssl = True
    ubus_client.session.get = MagicMock()
    ubus_client.session.post = MagicMock(
        return_value=MockResponse(
            200,
            {"jsonrpc": "2.0", "id": 1, "result": [0, {"ubus_rpc_session": "t"}]},
        )
    )

    await ubus_client.connect()

    ubus_client.session.get.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("result", "expected"),
    [
        ([{"system": {}, "uci": {}}], ["system", "uci"]),
        ({"system": {}, "uci": {}}, ["system", "uci"]),
    ],
)
async def test_ubus_list_objects_response_formats(
    ubus_client: UbusClient, result, expected
):
    """Test standard and direct object-map list responses."""
    ubus_client._connected = True
    ubus_client.session.post = MagicMock(
        return_value=MockResponse(200, {"result": result})
    )

    assert await ubus_client._list_objects() == expected


@pytest.mark.asyncio
async def test_ubus_list_objects_literal_wildcard(ubus_client: UbusClient):
    """Test probing core objects when a proxy treats the wildcard literally."""
    ubus_client._connected = True
    ubus_client.session.post = MagicMock(
        return_value=MockResponse(200, {"result": {"*": {}}})
    )
    ubus_client._get_object_methods = AsyncMock(
        side_effect=lambda name: {"methods": {}} if name in {"system", "uci"} else {}
    )

    assert await ubus_client._list_objects() == ["system", "uci"]


@pytest.mark.asyncio
async def test_ubus_get_object_methods_direct_response(ubus_client: UbusClient):
    """Test method discovery through a direct object-map response."""
    ubus_client.session.post = MagicMock(
        return_value=MockResponse(
            200, {"result": {"uci": {"get": {"config": "String"}}}}
        )
    )

    assert await ubus_client._get_object_methods("uci") == {"get": {"config": "String"}}


@pytest.mark.asyncio
async def test_ubus_get_device_info(ubus_client: UbusClient):
    """Test fetching device info."""
    ubus_client._session_id = "test_token"
    with patch.object(ubus_client, "_call", new_callable=AsyncMock) as mock_call:
        mock_call.return_value = {
            "model": "Test Router",
            "release": {
                "distribution": "OpenWrt",
                "version": "25.12",
                "revision": "r1",
                "target": "test/target",
            },
        }

        info = await ubus_client.get_device_info()
        assert info.model == "Test Router"
        assert info.release_version == "25.12"
        assert info.architecture == ""


@pytest.mark.asyncio
async def test_ubus_get_device_info_mac_shell_fallback(ubus_client: UbusClient):
    """Without a lan interface, the MAC comes from the shell via file.exec."""
    with (
        patch.object(
            ubus_client, "_call", new_callable=AsyncMock, return_value={"model": "R"}
        ),
        patch.object(
            ubus_client, "get_network_interfaces", new_callable=AsyncMock
        ) as mock_ifaces,
        patch.object(
            ubus_client, "execute_command", new_callable=AsyncMock
        ) as mock_exec,
    ):
        mock_ifaces.return_value = []
        mock_exec.return_value = "AA:BB:CC:DD:EE:FF\n"

        info = await ubus_client.get_device_info()

    assert info.mac_address == "aa:bb:cc:dd:ee:ff"
    assert "/sys/class/net/br-lan/address" in mock_exec.await_args.args[0]


@pytest.mark.asyncio
async def test_ubus_network_interfaces_fallback_to_ipv6_prefix_assignment(
    ubus_client: UbusClient,
):
    """Format IPv6 prefixes and prefix lengths from the ubus interface dump."""
    with patch.object(ubus_client, "_call", new_callable=AsyncMock) as mock_call:
        mock_call.side_effect = [
            {
                "interface": [
                    {
                        "interface": "lan",
                        "up": True,
                        "ipv6-address": [],
                        "ipv6-prefix": [{"address": "2001:db8:abcd::", "mask": 56}],
                        "ipv6-prefix-assignment": [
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
                    }
                ]
            },
            {},
        ]

        interfaces = await ubus_client.get_network_interfaces()

    assert interfaces[0].ipv6_address == "2001:db8::1"
    assert interfaces[0].ipv6_prefix == ["2001:db8:abcd::/56"]
    assert len(interfaces[0].ipv6_prefix_assignment) == 2


@pytest.mark.asyncio
async def test_ubus_get_sqm_status(ubus_client: UbusClient):
    """Test fetching SQM status via ubus."""
    ubus_client._session_id = "test_token"
    with patch.object(ubus_client, "_call", new_callable=AsyncMock) as mock_call:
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

        status = await ubus_client.get_sqm_status()
        assert len(status) == 1
        assert status[0].section_id == "eth0"
        assert status[0].enabled is True
        assert status[0].download == 100000


@pytest.mark.asyncio
async def test_ubus_set_sqm_config(ubus_client: UbusClient):
    """Test setting SQM config via ubus."""
    ubus_client._session_id = "test_token"
    with patch.object(ubus_client, "_call", new_callable=AsyncMock) as mock_call:
        await ubus_client.set_sqm_config("eth0", enabled=False, download=200000)

        # Should call uci set (at least twice) and commit
        assert mock_call.call_count >= 3

        # Check if enabled was set
        mock_call.assert_any_call(
            "uci",
            "set",
            {"config": "sqm", "section": "eth0", "values": {"enabled": "0"}},
        )
        # Check if download was set
        mock_call.assert_any_call(
            "uci",
            "set",
            {"config": "sqm", "section": "eth0", "values": {"download": "200000"}},
        )
        # Check commit
        mock_call.assert_any_call("uci", "commit", {"config": "sqm"})


@pytest.mark.asyncio
async def test_ubus_check_permissions(ubus_client: UbusClient):
    """Test checking permissions via ubus."""
    ubus_client._session_id = "test_token"
    from custom_components.openwrt.api.ubus import UbusPermissionError

    # Mock ubus 'session' list and 'uci' calls
    with (
        patch.object(ubus_client, "_call", new_callable=AsyncMock) as mock_call,
        patch.object(
            ubus_client,
            "execute_command",
            new_callable=AsyncMock,
        ) as mock_exec,
    ):

        def side_effect(obj, method, params=None):
            if obj == "session" and method == "list":
                # Return restricted permissions via session list
                return {"values": {"access": {"system": {"read": True, "write": True}}}}
            if obj == "uci" and method == "get":
                msg = "Access denied"
                raise UbusPermissionError(msg)
            return {}

        mock_call.side_effect = side_effect
        mock_exec.return_value = ""

        perms = await ubus_client.check_permissions()
        assert perms.read_system is True
        assert perms.write_system is True
        assert perms.read_network is False


@pytest.mark.asyncio
async def test_ubus_check_permissions_root(ubus_client: UbusClient):
    """Test checking permissions for root user."""
    ubus_client.username = "root"
    ubus_client._session_id = "test_token"

    with (
        patch.object(ubus_client, "_call", new_callable=AsyncMock) as mock_call,
        patch.object(
            ubus_client,
            "execute_command",
            new_callable=AsyncMock,
        ) as mock_exec,
    ):
        mock_call.return_value = {"values": {"access": {"*": {"*": True}}}}
        mock_exec.return_value = "exists"

        perms = await ubus_client.check_permissions()
        # Check a few key permissions that should be True for root
        assert perms.read_system is True
        assert perms.write_system is True
        assert perms.read_network is True
        assert perms.read_wireless is True
        assert perms.write_firewall is True
