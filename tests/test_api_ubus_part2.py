"""Test the OpenWrt Ubus API client."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.openwrt.api.provisioning import build_provision_script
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
@pytest.mark.parametrize(
    ("acls", "allowed"),
    [
        ({"ubus": {"file": ["exec"]}, "file": {"/bin/sh": ["exec"]}}, True),
        ({"ubus": {"file": ["*"]}, "file": {"/bin/*": ["read", "exec"]}}, True),
        ({"ubus": {"*": ["*"]}, "file": {"*": ["*"]}}, True),
        ({"ubus": {"file": ["exec"]}, "file": {"/bin/sh -c *": ["exec"]}}, True),
        ({"ubus": {"file": ["exec"]}, "file": {"/bin/sh -c id *": ["exec"]}}, False),
        ({"ubus": {"file": ["exec"]}}, False),
        ({"ubus": {"file": ["exec"]}, "file": {"/bin/sh": ["read"]}}, False),
        ({"ubus": {"file": ["exec"]}, "file": {"/usr/bin/id": ["exec"]}}, False),
        ({"ubus": {"hostapd.*": ["*"]}, "file": {"/bin/sh": ["exec"]}}, False),
        ({"ubus": {"sys": ["exec"]}, "file": {"/bin/sh": ["exec"]}}, False),
    ],
)
async def test_ubus_session_acl_shell_permissions(
    ubus_client: UbusClient, acls: dict[str, dict[str, list[str]]], allowed: bool
):
    """Shell features need ubus file.exec plus an exec grant on /bin/sh."""
    ubus_client._session_id = "test_token"
    with patch.object(ubus_client, "_call", new_callable=AsyncMock) as mock_call:
        mock_call.return_value = {"acls": acls}

        perms = await ubus_client.check_permissions()

    assert perms.write_devices is allowed
    assert perms.write_mqtt is allowed
    assert perms.read_batman is allowed


@pytest.mark.asyncio
async def test_ubus_provision_user(ubus_client: UbusClient):
    """Test user provisioning via ubus."""
    ubus_client._session_id = "test_token"
    with patch.object(
        ubus_client,
        "execute_command",
        new_callable=AsyncMock,
    ) as mock_exec:
        mock_exec.return_value = "LOG: Provisioning SUCCESS"

        result = await ubus_client.provision_user("homeassistant", "new-password")

        # provision_user returns (success: bool, error: str | None)
        success, error = result
        assert success is True
        assert error is None
        script = mock_exec.call_args[0][0]
        assert script == build_provision_script("homeassistant", "new-password")
        assert '$UCI set rpcd."$SECTION"=login' in script
        assert '$UCI set rpcd."$SECTION".password="\\$p\\$$USER"' in script
        assert "/etc/init.d/rpcd restart" in script


@pytest.mark.parametrize(
    "exec_result", [{"stdout": "LOG: Provisioning SUCCESS"}, OSError]
)
async def test_ubus_provision_tmp_file_is_private_and_removed(
    ubus_client: UbusClient, exec_result
):
    """The fallback's script file holds the password: new, owner-only, removed."""
    steps = []

    async def call(_obj, method, params):
        steps.append((method, params))
        if method == "exec" and exec_result is OSError:
            raise OSError
        return exec_result if method == "exec" else {}

    async def execute(cmd):
        steps.append(("sh", cmd))
        return ""

    with (
        patch.object(ubus_client, "_call", side_effect=call),
        patch.object(ubus_client, "execute_command", side_effect=execute),
    ):
        await ubus_client.provision_user("homeassistant", "new-password")
        await ubus_client.provision_user("homeassistant", "new-password")

    writes = [params for method, params in steps if method == "write"]
    paths = [w["path"] for w in writes]
    assert len(set(paths)) == 2  # never a file someone could have left there
    for write in writes:
        assert write["path"].startswith("/tmp/ha_provision.")
        assert write["mode"] == 0o600
        # Deleted by the script itself, in case the session ends before cleanup.
        assert write["data"].startswith('rm -f "$0"\n')
        written = steps.index(("write", write))
        assert steps[written + 1][0] == "exec"
        assert steps[written + 2] == ("remove", {"path": write["path"]})


@pytest.mark.asyncio
async def test_ubus_get_firewall_rules_anonymous(ubus_client: UbusClient):
    """Test fetching firewall rules with anonymous sections."""
    ubus_client._session_id = "test_token"
    with patch.object(ubus_client, "_call", new_callable=AsyncMock) as mock_call:
        mock_call.return_value = {
            "values": {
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
        }

        rules = await ubus_client.get_firewall_rules()
        assert len(rules) == 2

        assert rules[0].section_id == "@rule[0]"
        assert rules[0].name == "Allow-DHCP-Renew"
        assert rules[0].enabled is True

        assert rules[1].section_id == "@rule[1]"
        assert rules[1].name == "@rule[1]"
        assert rules[1].enabled is False


@pytest.mark.asyncio
async def test_ubus_get_connected_devices_wireless(ubus_client: UbusClient):
    """Test get_connected_devices parses iwinfo associations with interface and type in Ubus."""
    ubus_client._session_id = "test_token"
    ubus_client._connected = True
    ubus_client.packages.wireless = True
    ubus_client.trust_bridge_fdb = False
    ubus_client._list_objects = AsyncMock(return_value=["hostapd.wlan0"])

    with patch.object(ubus_client, "_call", new_callable=AsyncMock) as mock_call:

        def call_side_effect(object_name, method, *args, **kwargs):
            if object_name == "uci" and method == "get":
                return {"values": {}}
            if object_name == "network.wireless" and method == "status":
                return {
                    "radio0": {"interfaces": [{"ifname": "wlan0", "device": "wlan0"}]}
                }
            if object_name == "iwinfo" and method == "assoclist":
                return {
                    "results": [
                        {"mac": "00:11:22:33:44:55", "signal": -60, "noise": -90}
                    ]
                }
            if object_name.startswith("hostapd.") and method == "get_clients":
                return None
            return {}

        mock_call.side_effect = call_side_effect

        with (
            patch.object(
                ubus_client, "get_dhcp_leases", new_callable=AsyncMock
            ) as mock_dhcp,
            patch.object(
                ubus_client, "get_ip_neighbors", new_callable=AsyncMock
            ) as mock_neigh,
        ):
            mock_dhcp.return_value = []
            mock_neigh.return_value = []

            devices = await ubus_client.get_connected_devices()
            assert len(devices) == 1

            dev = devices[0]
            assert dev.mac == "00:11:22:33:44:55"
            assert dev.is_wireless is True
            assert dev.connected is True
            assert dev.interface == "wlan0"
            assert dev.connection_type == "wireless"
            assert dev.signal == -60
            assert dev.noise == -90


@pytest.mark.asyncio
async def test_ubus_get_wireless_interfaces_matching(ubus_client: UbusClient):
    """Test get_wireless_interfaces matches physical interfaces to UCI sections by SSID and band."""
    ubus_client._session_id = "test_token"
    ubus_client._connected = True
    ubus_client.packages.wireless = True

    with patch.object(ubus_client, "_call", new_callable=AsyncMock) as mock_call:

        def call_side_effect(object_name, method, params=None, *args, **kwargs):
            if object_name == "network.wireless" and method == "status":
                return {
                    "radio0": {
                        "config": {"band": "2g", "hwmode": "11g"},
                        "interfaces": [
                            {
                                "section": "default_radio0",
                                "ifname": "",
                                "config": {"ssid": "AP NYCR"},
                            }
                        ],
                    },
                    "radio1": {
                        "disabled": True,
                        "config": {"band": "5g", "hwmode": "11a"},
                        "interfaces": [
                            {
                                "section": "default_radio1",
                                "ifname": "",
                                "config": {"ssid": "AP NYCR"},
                            }
                        ],
                    },
                }
            if object_name == "iwinfo" and method == "devices":
                return ["wlan1", "wlan0"]
            if object_name == "iwinfo" and method == "info":
                device = params.get("device") if params else None
                if device == "wlan1":
                    return {
                        "ssid": "AP NYCR",
                        "frequency": 5180,
                        "bssid": "00:11:22:33:44:55",
                        "channel": 36,
                        "txpower": 23,
                    }
                if device == "wlan0":
                    return {
                        "ssid": "AP NYCR",
                        "frequency": 2412,
                        "bssid": "00:11:22:33:44:66",
                        "channel": 1,
                        "txpower": 20,
                    }
            return {}

        mock_call.side_effect = call_side_effect

        interfaces = await ubus_client.get_wireless_interfaces()
        assert len(interfaces) == 2

        wifi2g = next(w for w in interfaces if w.section == "default_radio0")
        assert wifi2g.name == "wlan0"
        assert wifi2g.ifname == "wlan0"
        assert wifi2g.band == "2.4 GHz"
        assert wifi2g.channel == 1
        assert wifi2g.txpower == 20
        assert wifi2g.radio_enabled is True

        wifi5g = next(w for w in interfaces if w.section == "default_radio1")
        assert wifi5g.name == "wlan1"
        assert wifi5g.ifname == "wlan1"
        assert wifi5g.band == "5 GHz"
        assert wifi5g.channel == 36
        assert wifi5g.txpower == 23
        assert wifi5g.radio_enabled is False


@pytest.mark.asyncio
async def test_ubus_rejects_invalid_reported_txpower(ubus_client: UbusClient) -> None:
    """Keep configured TX power when iwinfo reports an invalid zero value."""
    ubus_client.packages.wireless = True

    def call_side_effect(object_name, method, params=None, *args, **kwargs):
        if object_name == "network.wireless" and method == "status":
            return {
                "radio0": {
                    "config": {"band": "2g", "txpower": 17},
                    "interfaces": [
                        {
                            "section": "main",
                            "ifname": "wlan0",
                            "config": {"ssid": "Main"},
                        }
                    ],
                }
            }
        if object_name == "uci" and method == "get":
            return {}
        if object_name == "iwinfo" and method == "devices":
            return ["wlan0"]
        if object_name == "iwinfo" and method == "info":
            return {"ssid": "Main", "txpower": 0}
        return {}

    with patch.object(
        ubus_client,
        "_call",
        new_callable=AsyncMock,
        side_effect=call_side_effect,
    ):
        interfaces = await ubus_client.get_wireless_interfaces()

    assert interfaces[0].txpower == 17


@pytest.mark.asyncio
async def test_ubus_uci_only_interface_reads_radio_htmode(
    ubus_client: UbusClient,
) -> None:
    """Use the UCI radio's HT mode for an interface only present in UCI."""
    ubus_client.packages.wireless = True

    def call_side_effect(object_name, method, params=None, *args, **kwargs):
        if object_name == "network.wireless" and method == "status":
            return {"radio0": {"disabled": True, "config": {}, "interfaces": []}}
        if object_name == "uci" and method == "get":
            return {
                "values": {
                    "radio0": {
                        ".type": "wifi-device",
                        "band": "2g",
                        "htmode": "HE40",
                        "disabled": "1",
                    },
                    "main": {
                        ".type": "wifi-iface",
                        "device": "radio0",
                        "mode": "ap",
                        "ssid": "Main",
                    },
                }
            }
        return {}

    with patch.object(
        ubus_client,
        "_call",
        new_callable=AsyncMock,
        side_effect=call_side_effect,
    ):
        interfaces = await ubus_client.get_wireless_interfaces()

    assert len(interfaces) == 1
    assert interfaces[0].section == "main"
    assert interfaces[0].htmode == "HE40"


@pytest.mark.asyncio
async def test_ubus_wireless_skips_radio_info(ubus_client: UbusClient):
    """Test that physical radio names are not queried as iwinfo interfaces."""
    ubus_client.packages.wireless = True

    with patch.object(ubus_client, "_call", new_callable=AsyncMock) as mock_call:

        def call_side_effect(object_name, method, params=None, *args, **kwargs):
            if object_name == "network.wireless" and method == "status":
                return {
                    "radio0": {
                        "config": {"band": "2g"},
                        "interfaces": [
                            {
                                "section": "default_radio0",
                                "ifname": "wlan0",
                                "config": {"ssid": "Test"},
                            }
                        ],
                    }
                }
            if object_name == "iwinfo" and method == "devices":
                return ["radio0"]
            if object_name == "iwinfo" and method == "info":
                assert params == {"device": "wlan0"}
                return {"channel": 1}
            return {}

        mock_call.side_effect = call_side_effect

        interfaces = await ubus_client.get_wireless_interfaces()

    assert len(interfaces) == 1
    assert interfaces[0].channel == 1
