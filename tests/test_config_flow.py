"""Test the OpenWrt config flow."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# Mocking constants to ensure consistency
CONF_HOST = "host"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONNECTION_TYPE_UBUS = "ubus"
CONF_MQTT_PRESENCE = "mqtt_presence"


@pytest.fixture(autouse=True)
def bypass_setup_fixture():
    """Prevent setup."""
    with patch(
        "custom_components.openwrt.async_setup_entry",
        return_value=True,
    ):
        yield


async def test_full_user_flow(hass, run_step) -> None:
    """Test successful user flow with discovery and permissions."""
    from custom_components.openwrt.api.base import (
        DeviceInfo,
        OpenWrtPackages,
        OpenWrtPermissions,
    )
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    flow = OpenWrtConfigFlow()
    flow.hass = hass

    # 1. Welcome Step
    result = await flow.async_step_user()
    assert result["type"].lower() == "form"
    assert result["step_id"] == "user"

    # 2. Discovery Step (started by submitting Welcome)
    # Mock _async_probe_router to return exactly one router
    async def mock_probe_router(host, hostname=None):
        if host == "192.168.1.1":
            return {
                "host": "192.168.1.1",
                "hostname": "OpenWrt.local",
                "capabilities": ["ubus", "ssh"],
                "method": "ubus",
            }
        return None

    with (
        patch.object(flow, "_async_probe_router", side_effect=mock_probe_router),
        patch("homeassistant.components.network.async_get_adapters", return_value=[]),
    ):
        result = await run_step(flow, flow.async_step_user({"flow_type": "discovery"}))

    assert result["type"].lower() == "form"
    assert result["step_id"] == "confirm_discovery"

    # 3. Confirm Discovery Step
    result = await flow.async_step_confirm_discovery({"connection_type": "ubus"})
    assert result["type"].lower() == "form"
    assert result["step_id"] == "credentials"

    # 3. Credentials Step
    mock_client = AsyncMock()
    mock_client.connect.return_value = True
    mock_client.disconnect.return_value = None
    mock_client.get_device_info.return_value = DeviceInfo(
        hostname="OpenWrtTest",
        mac_address="AA:BB:CC:DD:EE:FF",
    )
    mock_client.check_permissions.return_value = OpenWrtPermissions(read_system=True)
    mock_client.check_packages.return_value = OpenWrtPackages(sqm_scripts=True)

    with (
        patch(
            "custom_components.openwrt.config_flow.create_client",
            return_value=mock_client,
        ),
        patch(
            "custom_components.openwrt.coordinator.create_client",
            return_value=mock_client,
        ),
        patch(
            "custom_components.openwrt.config_flow.translation.async_get_translations",
            new_callable=AsyncMock,
            return_value={},
        ),
    ):
        mock_client.user_exists.return_value = False
        result = await run_step(
            flow,
            flow.async_step_credentials(
                {"username": "root", "password": "password", "use_ssl": False},
            ),
        )

        assert result["step_id"] == "provision_user"

        # 4. Provision -> Permissions
        result = await flow.async_step_provision_user({"mode": "skip"})
        assert result["step_id"] == "permissions_ubus"

        # 5. Permissions -> Packages
        result = await flow.async_step_permissions({})
        assert result["step_id"] == "packages"

        # 6. Packages without Device Tracking -> Create Entry (no MQTT presence)
        with patch.object(flow, "_create_entry", return_value={"type": "create_entry"}):
            result = await flow.async_step_packages({})
            assert result["type"].lower() == "create_entry"

        assert flow.unique_id == "aa:bb:cc:dd:ee:ff"


async def test_full_user_flow_with_check_errors(hass, run_step) -> None:
    """Test user flow when permission and package checks fail."""
    from custom_components.openwrt.api.base import DeviceInfo
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    flow = OpenWrtConfigFlow()
    flow.hass = hass

    # 1. Welcome
    await flow.async_step_user()

    # 2. Discovery -> Credentials
    async def mock_probe_router(host, hostname=None):
        if host == "192.168.1.1":
            return {
                "host": "192.168.1.1",
                "hostname": "192.168.1.1",
                "capabilities": ["ubus"],
                "method": "ubus",
            }
        return None

    with (
        patch.object(flow, "_async_probe_router", side_effect=mock_probe_router),
        patch("homeassistant.components.network.async_get_adapters", return_value=[]),
    ):
        # Welcome -> Discovery -> Confirm
        await run_step(flow, flow.async_step_user({"flow_type": "discovery"}))
        await flow.async_step_confirm_discovery({"connection_type": "ubus"})

    # 3. Credentials
    mock_client = AsyncMock()
    mock_client.connect.return_value = True
    mock_client.disconnect.return_value = None
    mock_client.get_device_info.return_value = DeviceInfo(
        hostname="OpenWrtTest",
        mac_address="AA:BB:CC:DD:EE:FF",
    )
    mock_client.check_permissions.side_effect = Exception("Permission Error")
    mock_client.check_packages.side_effect = Exception("Package Error")

    with (
        patch(
            "custom_components.openwrt.config_flow.create_client",
            return_value=mock_client,
        ),
        patch(
            "custom_components.openwrt.coordinator.create_client",
            return_value=mock_client,
        ),
    ):
        mock_client.user_exists.return_value = False
        result = await run_step(
            flow,
            flow.async_step_credentials(
                {"username": "root", "password": "password", "use_ssl": False},
            ),
        )

    assert result["step_id"] == "provision_user"

    # 4. Provision -> MQTT Presence (skips permissions/packages because of errors)
    with patch("custom_components.openwrt.config_flow.asyncio.sleep"):
        result = await flow.async_step_provision_user({"mode": "skip"})

    assert result["step_id"] == "mqtt_presence"

    # 5. MQTT Presence -> Create Entry
    with patch.object(flow, "_create_entry", return_value={"type": "create_entry"}):
        result = await flow.async_step_mqtt_presence({CONF_MQTT_PRESENCE: False})
        assert result["type"].lower() == "create_entry"

    assert flow.unique_id == "aa:bb:cc:dd:ee:ff"


async def test_config_flow_default_connection_type(hass, run_step) -> None:
    """Test that the default connection type is LuCI RPC."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow
    from custom_components.openwrt.const import CONNECTION_TYPE_LUCI_RPC

    flow = OpenWrtConfigFlow()
    flow.hass = hass

    # 1. Welcome
    await flow.async_step_user()

    # 2. Discovery (submitted Welcome, mock no routers found)
    with (
        patch("asyncio.open_connection", side_effect=ConnectionRefusedError()),
        patch("homeassistant.components.network.async_get_adapters", return_value=[]),
    ):
        result = await run_step(flow, flow.async_step_user({"flow_type": "discovery"}))

    # Should land in manual_entry (fallback for no discovery)
    assert result["type"].lower() == "form"
    assert result["step_id"] == "manual_entry"

    # Check schema for default connection type
    schema = result["data_schema"]
    for key in schema.schema:
        if key == "connection_type":
            assert key.default() == CONNECTION_TYPE_LUCI_RPC
            break
    else:
        pytest.fail("connection_type not found in schema")


async def test_multi_router_selection(hass, run_step) -> None:
    """Test selection screen when multiple routers are found."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    flow = OpenWrtConfigFlow()
    flow.hass = hass

    # 1. Welcome
    await flow.async_step_user()

    # 2. Discovery -> Finds 2 routers
    mock_writer = AsyncMock()
    mock_writer.close = MagicMock()
    mock_writer.wait_closed = AsyncMock()

    async def side_effect(host, port):
        # Allow two hosts to be reachable
        if host in ["192.168.1.1", "192.168.0.1"]:
            return AsyncMock(), mock_writer
        raise ConnectionRefusedError()

    with (
        patch("asyncio.open_connection", side_effect=side_effect),
        patch(
            "socket.gethostbyaddr",
            side_effect=[("Router1", [], []), ("Router2", [], [])],
        ),
        patch(
            "custom_components.openwrt.config_flow.OpenWrtConfigFlow._async_probe_openwrt",
            return_value=[CONNECTION_TYPE_UBUS],
        ),
        patch(
            "custom_components.openwrt.config_flow.OpenWrtConfigFlow._async_check_reachable",
            return_value=True,
        ),
        patch("homeassistant.components.network.async_get_adapters", return_value=[]),
    ):
        result = await run_step(flow, flow.async_step_user({"flow_type": "discovery"}))

    assert result["type"].lower() == "form"
    assert result["step_id"] == "select_device"

    # 3. Selection Step
    # The label is now more complex: "Router1 (192.168.1.1) - UBUS [Available: ubus, ssh]"
    # But for the form submission, we only need the value (IP)
    result = await flow.async_step_select_device({"device": "192.168.1.1"})
    assert result["step_id"] == "confirm_discovery"
    result = await flow.async_step_confirm_discovery({"connection_type": "ubus"})
    assert result["step_id"] == "credentials"


def _mock_configured_router(hass, data, host="192.168.1.2"):
    """Register a configured router entry whose coordinator holds data."""
    from custom_components.openwrt.const import DATA_COORDINATOR, DOMAIN

    entry = MagicMock()
    entry.data = {CONF_HOST: host}
    entry.entry_id = "main_router"
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {
        DATA_COORDINATOR: MagicMock(data=data),
    }
    return patch.object(hass.config_entries, "async_entries", return_value=[entry])


async def test_discovery_probes_hosts_known_to_configured_routers(
    hass, run_step
) -> None:
    """Test the scan probes only LAN hosts known to configured routers."""
    from custom_components.openwrt.api.base import OpenWrtData
    from custom_components.openwrt.api.models.network import (
        DhcpLease,
        IpNeighbor,
    )
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    data = OpenWrtData(
        dhcp_leases=[DhcpLease(hostname="ap-office", ip="172.16.0.1")],
        ip_neighbors=[
            IpNeighbor(ip="192.168.1.2"),
            IpNeighbor(ip="fe80::1"),
            IpNeighbor(ip="8.8.8.8"),
            IpNeighbor(ip="127.0.0.1"),
            IpNeighbor(ip="169.254.1.1"),
            IpNeighbor(ip=""),
        ],
    )
    probed: list[str] = []

    async def mock_probe_router(host, hostname=None):
        probed.append(host)
        if host == "172.16.0.1":
            return {
                "host": host,
                "hostname": "ap-office",
                "capabilities": ["ubus"],
                "method": "ubus",
            }
        return None

    with (
        _mock_configured_router(hass, data),
        patch.object(flow, "_async_probe_router", side_effect=mock_probe_router),
        patch("homeassistant.components.network.async_get_adapters", return_value=[]),
    ):
        result = await run_step(flow, flow.async_step_user({"flow_type": "discovery"}))

    # The default gateways plus the leased host; the configured router itself,
    # IPv6, public, loopback, link-local and empty addresses are skipped
    assert sorted(probed) == sorted(
        ["192.168.1.1", "192.168.0.1", "10.0.0.1", "172.16.0.1"]
    )
    assert result["step_id"] == "confirm_discovery"
    assert flow._discovered_routers[0]["host"] == "172.16.0.1"


async def test_discovery_caps_hosts_known_to_configured_routers(hass) -> None:
    """Test the scan does not probe an unbounded number of known hosts."""
    from custom_components.openwrt.api.base import OpenWrtData
    from custom_components.openwrt.api.models.network import IpNeighbor
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow
    from custom_components.openwrt.flows.discovery import MAX_KNOWN_HOSTS_TO_PROBE

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    data = OpenWrtData(
        ip_neighbors=[IpNeighbor(ip=f"10.0.1.{i}") for i in range(2, 254)],
    )

    with (
        _mock_configured_router(hass, data),
        patch("homeassistant.components.network.async_get_adapters", return_value=[]),
    ):
        hosts = await flow._async_get_potential_hosts()

    assert len(hosts) == 3 + MAX_KNOWN_HOSTS_TO_PROBE


async def test_discovery_only_guesses_gateways_on_enabled_lan_adapters(hass) -> None:
    """Test loopback, link-local and disabled (e.g. Docker) adapters are skipped."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    def adapter(name, address, enabled):
        return {
            "name": name,
            "enabled": enabled,
            "ipv4": [{"address": address, "network_prefix": 24}],
            "ipv6": [],
        }

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    adapters = [
        adapter("lo", "127.0.0.1", True),
        adapter("eth0", "192.0.2.15", True),
        adapter("eth1", "169.254.83.107", True),
        adapter("docker0", "198.51.100.1", False),
    ]

    with patch(
        "homeassistant.components.network.async_get_adapters", return_value=adapters
    ):
        hosts = await flow._async_get_potential_hosts()

    assert hosts == {
        "192.168.1.1",
        "192.168.0.1",
        "10.0.0.1",
        "192.0.2.1",
        "192.0.2.254",
    }


@pytest.mark.parametrize(
    ("address", "prefix", "gateways"),
    [
        ("192.0.2.15", 24, {"192.0.2.1", "192.0.2.254"}),
        ("198.18.5.7", 16, {"198.18.0.1", "198.18.255.254"}),
        ("198.51.101.20", 23, {"198.51.100.1", "198.51.101.254"}),
        ("203.0.113.10", 30, {"203.0.113.9"}),
        ("203.0.113.10", 31, set()),
        ("203.0.113.10", 32, set()),
    ],
)
async def test_discovery_guesses_gateways_from_adapter_prefix(
    hass, address, prefix, gateways
) -> None:
    """Test the guesses are the first and last usable hosts of the real network."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    adapters = [
        {
            "name": "eth0",
            "enabled": True,
            "ipv4": [{"address": address, "network_prefix": prefix}],
            "ipv6": [],
        }
    ]

    with patch("homeassistant.components.network.async_get_adapters", return_value=[]):
        defaults = await flow._async_get_potential_hosts()
    with patch(
        "homeassistant.components.network.async_get_adapters", return_value=adapters
    ):
        hosts = await flow._async_get_potential_hosts()

    assert hosts - defaults == gateways


async def test_discovery_skips_router_configured_by_hostname(hass, run_step) -> None:
    """Test a router configured by hostname is not probed or offered again."""
    from custom_components.openwrt.api.base import OpenWrtData
    from custom_components.openwrt.api.models.network import DhcpLease
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    data = OpenWrtData(
        local_ips={"192.168.1.1", "172.16.0.1"},
        dhcp_leases=[DhcpLease(ip="172.16.0.1")],
    )
    probed: list[str] = []

    async def mock_probe_router(host, hostname=None):
        probed.append(host)
        return {"host": host, "hostname": host, "capabilities": [], "method": "ubus"}

    with (
        _mock_configured_router(hass, data, host="router.lan"),
        patch.object(flow, "_async_probe_router", side_effect=mock_probe_router),
        patch("homeassistant.components.network.async_get_adapters", return_value=[]),
    ):
        result = await run_step(flow, flow.async_step_user({"flow_type": "discovery"}))

    # The default gateways are still probed, but the configured router is not
    # offered again under one of its own IPs
    assert sorted(probed) == sorted(["192.168.1.1", "192.168.0.1", "10.0.0.1"])
    assert {r["host"] for r in flow._discovered_routers} == {
        "192.168.0.1",
        "10.0.0.1",
    }
    assert result["step_id"] == "select_device"


async def test_discovery_limits_concurrent_reverse_dns(hass) -> None:
    """Test the scan does not fill the executor with reverse DNS lookups."""
    import asyncio
    import socket

    from custom_components.openwrt.config_flow import OpenWrtConfigFlow
    from custom_components.openwrt.flows.discovery import MAX_CONCURRENT_REVERSE_DNS

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    in_flight = peak = 0

    async def mock_run_in_executor(executor, func, *args):
        nonlocal in_flight, peak
        in_flight += 1
        peak = max(peak, in_flight)
        await asyncio.sleep(0.01)
        in_flight -= 1
        raise socket.herror

    with (
        patch.object(
            asyncio.get_running_loop(), "run_in_executor", mock_run_in_executor
        ),
        patch.object(flow, "_async_check_reachable", return_value=False),
    ):
        await asyncio.gather(
            *(flow._async_probe_router(f"10.0.1.{i}") for i in range(2, 102))
        )

    assert peak == MAX_CONCURRENT_REVERSE_DNS


async def test_dhcp_discovery(hass) -> None:
    """Test successful DHCP discovery."""

    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {}

    discovery_info = MagicMock()
    discovery_info.ip = "192.168.1.1"
    discovery_info.hostname = "OpenWrt"
    discovery_info.macaddress = "D4:BC:52:12:34:56"

    with (
        patch(
            "custom_components.openwrt.config_flow.OpenWrtConfigFlow._async_probe_router",
        ) as mock_probe,
        patch(
            "custom_components.openwrt.config_flow.OpenWrtConfigFlow.async_set_unique_id",
        ) as mock_set_uid,
    ):
        mock_probe.return_value = {
            "host": "192.168.1.1",
            "hostname": "OpenWrt",
            "capabilities": ["ubus", "ssh"],
            "method": "ubus",
        }
        result = await flow.async_step_dhcp(discovery_info)

    assert result["type"].lower() == "form"
    assert result["step_id"] == "confirm_discovery"
    mock_set_uid.assert_called_with("d4:bc:52:12:34:56")
    mock_probe.assert_called_with("192.168.1.1", "OpenWrt")

    # Follow through confirmation
    result = await flow.async_step_confirm_discovery({})
    assert result["step_id"] == "credentials"


async def test_zeroconf_discovery(hass) -> None:
    """Test successful Zeroconf discovery."""

    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {}

    discovery_info = MagicMock()
    discovery_info.host = "192.168.1.1"
    discovery_info.hostname = "OpenWrt.local."
    discovery_info.type = "_luci._tcp.local."
    discovery_info.name = "OpenWrt._luci._tcp.local."
    discovery_info.properties = {}

    with (
        patch(
            "custom_components.openwrt.config_flow.OpenWrtConfigFlow._async_probe_router",
        ) as mock_probe,
        patch(
            "custom_components.openwrt.config_flow.OpenWrtConfigFlow.async_set_unique_id",
        ) as mock_set_uid,
    ):
        mock_probe.return_value = {
            "host": "192.168.1.1",
            "hostname": "OpenWrt",
            "capabilities": ["ubus"],
            "method": "ubus",
        }
        result = await flow.async_step_zeroconf(discovery_info)

    assert result["type"].lower() == "form"
    assert result["step_id"] == "confirm_discovery"
    mock_set_uid.assert_called_with("192.168.1.1")
    mock_probe.assert_called_with("192.168.1.1", "OpenWrt._luci._tcp.local.")

    # Follow through confirmation
    result = await flow.async_step_confirm_discovery({})
    assert result["step_id"] == "credentials"


async def test_provision_failed_step(hass) -> None:
    """Test provision_failed step display and form submission."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow._provision_error = "Provisioning error test"

    # Display form
    result = await flow.async_step_provision_failed()
    assert result["type"].lower() == "form"
    assert result["step_id"] == "provision_failed"

    # Submitting form proceeds to permissions
    with patch.object(
        flow, "async_step_permissions", new_callable=AsyncMock
    ) as mock_disp:
        mock_disp.return_value = {"type": "form", "step_id": "permissions_ubus"}
        result = await flow.async_step_provision_failed({})
        mock_disp.assert_called_once()
        assert result["step_id"] == "permissions_ubus"


async def test_run_repair_waits_for_services(hass, run_step) -> None:
    """Repair installs with a long timeout and retries the test while uhttpd restarts."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow
    from custom_components.openwrt.flows.provisioning import PACKAGE_INSTALL_TIMEOUT

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow._data = {"host": "192.0.2.1", "connection_type": "luci_rpc"}
    flow._diagnostic_report = "RPC endpoint returned 404"

    ssh = MagicMock()
    ssh.connect = AsyncMock(return_value=True)
    ssh.disconnect = AsyncMock()
    ssh.execute_command = AsyncMock(return_value="/usr/bin/apk")
    with (
        patch(
            "custom_components.openwrt.flows.provisioning.SshClient",
            return_value=ssh,
        ),
        patch(
            "custom_components.openwrt.flows.provisioning.asyncio.sleep",
            new_callable=AsyncMock,
        ),
        patch.object(
            flow,
            "_test_connection",
            new_callable=AsyncMock,
            side_effect=["cannot_connect", "cannot_connect", None],
        ) as mock_test,
        patch.object(flow, "_async_set_unique_id_and_check", new_callable=AsyncMock),
    ):
        result = await run_step(flow, flow.async_step_run_repair())

    assert result["step_id"] == "repair_success"
    assert mock_test.await_count == 3
    ssh.execute_command.assert_any_await(
        "apk update && apk add luci-mod-rpc", timeout=PACKAGE_INSTALL_TIMEOUT
    )


async def test_repair_success_continues_like_setup(hass) -> None:
    """Without permission or package results, a repair continues to the setup steps."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow._data = {
        "host": "192.0.2.1",
        "connection_type": "ubus",
        "username": "homeassistant",
    }

    result = await flow.async_step_repair_success({})

    assert result.get("step_id") == "mqtt_presence"


async def test_diagnostics_offers_repair_or_login(hass) -> None:
    """The report ends in a menu: repair (asking for SSH unless root) or log in again."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow._data = {"host": "192.0.2.1", "username": "homeassistant", "password": "x"}
    flow._diagnostic_report = "RPC endpoint returned 404"

    with patch(
        "custom_components.openwrt.flows.provisioning.translation.async_get_translations",
        AsyncMock(return_value={}),
    ):
        result = await flow.async_step_diagnostics()
    assert result["type"] == "MENU"
    assert result["menu_options"] == ["start_repair", "login"]
    assert result["description_placeholders"]["report"] == "RPC endpoint returned 404"

    # Back to the form the failed login came from, such as the SSH one
    flow._connection_form = flow.async_step_ssh
    result = await flow.async_step_login()
    assert result["step_id"] == "ssh"

    result = await flow.async_step_start_repair()
    assert result["step_id"] == "repair_credentials"

    flow._data["username"] = "root"
    with patch.object(flow, "async_step_run_repair", AsyncMock()) as run_repair:
        await flow.async_step_start_repair()
    run_repair.assert_awaited_once()
    assert (flow._repair_username, flow._repair_password) == ("root", "x")


async def test_repair_failed_step(hass, run_step) -> None:
    """A failed repair can be retried or left via the diagnostics step."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow._data = {"host": "192.0.2.1", "connection_type": "luci_rpc"}

    with patch(
        "custom_components.openwrt.flows.provisioning.SshClient"
    ) as mock_ssh_cls:
        mock_ssh_cls.return_value.connect = AsyncMock(side_effect=OSError("no route"))
        result = await run_step(flow, flow.async_step_run_repair())
    assert result["type"] == "MENU"
    assert result["step_id"] == "repair_failed"
    assert result["menu_options"] == ["run_repair", "diagnostics"]
    assert "no route" in result["description_placeholders"]["error"]


async def test_repair_retry_installs_again(hass, run_step) -> None:
    """The failed connection test must not stop a retry from installing again."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow
    from custom_components.openwrt.flows.provisioning import PACKAGE_INSTALL_TIMEOUT

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow._data = {"host": "192.0.2.1", "connection_type": "luci_rpc"}
    flow._diagnostic_report = "RPC endpoint returned 404"

    async def failed_test(_data):
        flow._diagnostic_report = None  # as _test_connection does
        return "cannot_connect"

    ssh = MagicMock()
    ssh.connect = AsyncMock(return_value=True)
    ssh.disconnect = AsyncMock()
    ssh.execute_command = AsyncMock(return_value="/usr/bin/apk")
    with (
        patch(
            "custom_components.openwrt.flows.provisioning.SshClient",
            return_value=ssh,
        ),
        patch(
            "custom_components.openwrt.flows.provisioning.asyncio.sleep",
            new_callable=AsyncMock,
        ),
        patch.object(flow, "_test_connection", side_effect=failed_test),
    ):
        result = await run_step(flow, flow.async_step_run_repair())
        assert result["step_id"] == "repair_failed"
        assert "run_repair" in result["menu_options"]
        result = await run_step(flow, flow.async_step_run_repair())

    assert result["step_id"] == "repair_failed"
    installs = [
        c
        for c in ssh.execute_command.await_args_list
        if c.args[0] == "apk update && apk add luci-mod-rpc"
    ]
    assert len(installs) == 2
    assert installs[1].kwargs == {"timeout": PACKAGE_INSTALL_TIMEOUT}


async def test_run_repair_lets_abort_through(hass, run_step) -> None:
    """An already configured router aborts the flow instead of failing the repair."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    class AbortFlow(Exception):  # stands in for HA's, which tests mock
        pass

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow._data = {"host": "192.0.2.1", "connection_type": "luci_rpc"}

    ssh = MagicMock()
    ssh.connect = AsyncMock(return_value=True)
    ssh.disconnect = AsyncMock()
    ssh.execute_command = AsyncMock(return_value="")
    with (
        patch(
            "custom_components.openwrt.flows.provisioning.SshClient",
            return_value=ssh,
        ),
        patch(
            "custom_components.openwrt.flows.provisioning.asyncio.sleep",
            new_callable=AsyncMock,
        ),
        patch.object(
            flow, "_test_connection", new_callable=AsyncMock, return_value=None
        ),
        patch.object(
            flow,
            "_async_set_unique_id_and_check",
            new_callable=AsyncMock,
            side_effect=AbortFlow("already_configured"),
        ),
        pytest.raises(AbortFlow),
    ):
        await run_step(flow, flow.async_step_run_repair())


async def test_ssdp_discovery(hass) -> None:
    """Test successful SSDP discovery and duplicate host abort."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {}

    discovery_info = MagicMock()
    discovery_info.ssdp_location = "http://192.168.1.1:5000/rootDesc.xml"
    discovery_info.upnp = {
        "serialNumber": "02:00:00:12:34:56",
        "friendlyName": "OpenWrt router",
    }

    with (
        patch(
            "custom_components.openwrt.config_flow.OpenWrtConfigFlow._async_probe_router",
        ) as mock_probe,
        patch(
            "custom_components.openwrt.config_flow.OpenWrtConfigFlow.async_set_unique_id",
        ) as mock_set_uid,
        patch(
            "custom_components.openwrt.config_flow.OpenWrtConfigFlow._async_abort_entries_match",
        ) as mock_abort_match,
    ):
        mock_probe.return_value = {
            "host": "192.168.1.1",
            "hostname": "OpenWrt",
            "capabilities": ["ubus", "ssh"],
            "method": "ubus",
        }
        result = await flow.async_step_ssdp(discovery_info)

    assert result["type"].lower() == "form"
    assert result["step_id"] == "confirm_discovery"
    mock_abort_match.assert_called_with({"host": "192.168.1.1"})
    mock_set_uid.assert_called_with("02:00:00:12:34:56")


async def test_selective_tracking_populates_saved_macs(hass) -> None:
    """Test that selective_tracking step pre-populates previously saved MAC addresses (#206)."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow
    from custom_components.openwrt.const import (
        CONF_MANUAL_TRACKED_DEVICES,
        CONF_TRACKED_DEVICES,
    )

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    saved_manual = "11:22:33:44:55:66\naa:bb:cc:dd:ee:ff"
    saved_tracked = ["11:22:33:44:55:66"]

    flow._data = {
        "host": "192.168.1.1",
        "connection_type": "ubus",
        CONF_MANUAL_TRACKED_DEVICES: saved_manual,
        CONF_TRACKED_DEVICES: saved_tracked,
    }

    mock_client = AsyncMock()
    mock_client.connect.return_value = True
    mock_client.disconnect.return_value = None
    mock_client.get_connected_devices.return_value = []
    mock_client.get_dhcp_leases.return_value = []

    with patch(
        "custom_components.openwrt.config_flow.create_client",
        return_value=mock_client,
    ):
        result = await flow.async_step_selective_tracking()
        assert result["type"].lower() == "form"
        assert result["step_id"] == "selective_tracking"

        schema = result["data_schema"].schema
        manual_key = next(
            k
            for k in schema
            if getattr(k, "schema", None) == CONF_MANUAL_TRACKED_DEVICES
        )
        tracked_key = next(
            k for k in schema if getattr(k, "schema", None) == CONF_TRACKED_DEVICES
        )

        assert manual_key.default() == saved_manual
        assert tracked_key.default() == saved_tracked


def _router_discovery(step: str) -> MagicMock:
    """Return discovery info for the router at 192.168.1.1 from one source."""
    info = MagicMock()
    if step == "ssdp":
        info.ssdp_location = "http://192.168.1.1:5000/rootDesc.xml"
        info.upnp = {"serialNumber": "D4BC52123456"}
    elif step == "dhcp":
        info.ip = "192.168.1.1"
        info.hostname = "OpenWrt"
        info.macaddress = "D4BC52123456"
    else:
        info.host = "192.168.1.1"
        info.name = "OpenWrt._luci._tcp.local."
        info.properties = {"mac": "D4:BC:52:12:34:56"}
    return info


@pytest.mark.parametrize("step", ["ssdp", "dhcp", "zeroconf"])
@pytest.mark.parametrize(
    ("configured_host", "expected_updates"),
    [
        # Configured by hostname: keep it, its TLS certificate may name it
        ("openwrt.lan", None),
        # Configured by IP: follow the router to its new address
        ("192.168.1.2", {"host": "192.168.1.1"}),
        # Configured by IPv6, stored in brackets for the URL
        ("[fd00::1]", {"host": "192.168.1.1"}),
        # Not configured yet: the abort check finds no entry to update
        (None, {"host": "192.168.1.1"}),
    ],
)
async def test_discovery_keeps_configured_hostname(
    hass, step, configured_host, expected_updates
) -> None:
    """Test discovery replaces a configured IP but never a configured hostname."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {}
    entry = None
    if configured_host is not None:
        entry = MagicMock()
        entry.data = {"host": configured_host}
    hass.config_entries.async_entry_for_domain_unique_id.return_value = entry

    with (
        patch.object(flow, "_async_abort_entries_match"),
        patch.object(flow, "async_set_unique_id") as set_unique_id,
        patch.object(flow, "_abort_if_unique_id_configured") as abort,
        patch.object(flow, "_async_probe_router", return_value=None),
    ):
        result = await getattr(flow, f"async_step_{step}")(_router_discovery(step))

    assert result["reason"] == "not_openwrt"
    set_unique_id.assert_called_once_with("d4:bc:52:12:34:56")
    abort.assert_called_once_with(updates=expected_updates)
    hass.config_entries.async_entry_for_domain_unique_id.assert_called_once_with(
        "openwrt", "d4:bc:52:12:34:56"
    )
