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
@pytest.fixture(autouse=True)
def bypass_setup_fixture():
    """Prevent setup."""
    with patch(
        "custom_components.openwrt.async_setup_entry",
        return_value=True,
    ):
        yield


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
