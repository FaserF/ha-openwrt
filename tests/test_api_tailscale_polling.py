"""Tests for Tailscale polling, OpenVPN exclusion, and package detection."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.openwrt.api.base import (
    OpenWrtData,
    OpenWrtPackages,
    OpenWrtPermissions,
    TailscaleStatus,
)
from custom_components.openwrt.api.luci_rpc import LuciRpcClient
from custom_components.openwrt.api.ssh import SshClient
from custom_components.openwrt.api.ubus import UbusClient

HOST = "192.0.2.1"


def _mock_all_data_client(packages: OpenWrtPackages) -> UbusClient:
    """Return a UbusClient whose data getters are all mocked."""
    client = UbusClient(MagicMock(), MagicMock(), HOST, "user", "pass")
    for name in (
        "get_system_resources",
        "get_device_info",
        "get_qmodem_info",
        "get_latency",
        "get_external_ip",
        "get_gateway_mac",
        "get_wps_status",
    ):
        setattr(client, name, AsyncMock())
    for name in (
        "get_network_interfaces",
        "get_connected_devices",
        "get_services",
        "get_leds",
        "get_firewall_redirects",
        "get_firewall_rules",
        "get_access_control",
        "get_sqm_status",
        "get_wireguard_interfaces",
        "get_system_logs",
        "get_ip_neighbors",
        "get_mwan_status",
        "get_vpn_status",
        "get_wifi_credentials",
        "get_dhcp_leases",
        "get_lldp_neighbors",
        "get_upnp_mappings",
    ):
        setattr(client, name, AsyncMock(return_value=[]))
    client.get_local_macs = AsyncMock(return_value=set())
    client.get_local_ips = AsyncMock(return_value=set())
    client.check_packages = AsyncMock(return_value=packages)
    client.check_permissions = AsyncMock(return_value=OpenWrtPermissions(read_vpn=True))
    client.is_reboot_required = AsyncMock(return_value=False)
    client._call = AsyncMock(return_value={})
    client.execute_command = AsyncMock(return_value="")
    client.read_file = AsyncMock(return_value=None)
    return client


async def test_get_all_data_polls_tailscale_in_medium_tier() -> None:
    """Status is fetched when installed and cached for fast polls."""
    client = _mock_all_data_client(OpenWrtPackages(tailscale=True))
    status = TailscaleStatus(daemon_running=True, backend_state="running")
    client.get_tailscale_status = AsyncMock(return_value=status)
    client.coordinator = MagicMock()
    client.coordinator.data = OpenWrtData()

    data = await client.get_all_data()

    client.get_tailscale_status.assert_awaited_once()
    assert data.tailscale is status
    assert client._cached_medium_data["tailscale"] is status


async def test_get_all_data_keeps_previous_status_on_unknown() -> None:
    """An unknown (None) result keeps the previous status."""
    client = _mock_all_data_client(OpenWrtPackages(tailscale=True))
    client.get_tailscale_status = AsyncMock(return_value=None)
    previous = TailscaleStatus(daemon_running=True, backend_state="running")
    client.coordinator = MagicMock()
    client.coordinator.data = OpenWrtData(tailscale=previous)

    data = await client.get_all_data()

    assert data.tailscale is previous


async def test_get_all_data_drops_status_when_uninstalled() -> None:
    """No polling and no stale status once the package is gone."""
    client = _mock_all_data_client(OpenWrtPackages(tailscale=False))
    client.get_tailscale_status = AsyncMock()
    client.coordinator = MagicMock()
    client.coordinator.data = OpenWrtData(
        tailscale=TailscaleStatus(daemon_running=True, backend_state="running")
    )

    data = await client.get_all_data()

    client.get_tailscale_status.assert_not_awaited()
    assert data.tailscale is None


async def test_openvpn_tun_scan_skips_tailscale() -> None:
    """tailscale0 is never reported as an OpenVPN tunnel."""
    client = UbusClient(MagicMock(), MagicMock(), HOST, "user", "pass")

    async def fake_exec(command: str) -> str:
        if command.startswith("pgrep -a openvpn"):
            return "1234 /usr/sbin/openvpn --config /etc/openvpn/client.conf"
        if command.startswith("ip -br link show type tun"):
            return "tun0             UNKNOWN\ntailscale0       UNKNOWN"
        if command.startswith("cat /sys/class/net/"):
            return "42"
        return ""

    with patch.object(client, "execute_command", side_effect=fake_exec):
        interfaces = await client.get_vpn_status()

    assert [i.name for i in interfaces] == ["tun0"]


def _probe(length: int, ones: set[int]) -> str:
    return "\n".join("1" if i in ones else "0" for i in range(length)) + "\n"


@pytest.mark.parametrize("index", [25, 26])
async def test_ubus_detects_tailscale(index: int) -> None:
    """ubus batch probe: trailing indices 25/26 are /usr/sbin and /usr/bin."""
    client = UbusClient(MagicMock(), MagicMock(), HOST, "user", "pass")

    def call_side_effect(obj, method, params=None):
        if obj == "file" and method == "exec":
            return {"stdout": _probe(27, {index})}
        return {}

    with (
        patch.object(client, "_list_objects", new_callable=AsyncMock, return_value=[]),
        patch.object(client, "_call", new_callable=AsyncMock) as mock_call,
        patch.object(
            client, "get_installed_packages", new_callable=AsyncMock, return_value=[]
        ),
    ):
        mock_call.side_effect = call_side_effect
        packages = await client.check_packages()

    assert packages.tailscale is True
    # Neighbouring positional indices are untouched.
    assert packages.timeout is False
    assert packages.stty is False


async def test_ubus_without_tailscale() -> None:
    """Old 25-line probe output (no tailscale) leaves the package False."""
    client = UbusClient(MagicMock(), MagicMock(), HOST, "user", "pass")

    def call_side_effect(obj, method, params=None):
        if obj == "file" and method == "exec":
            return {"stdout": _probe(25, {23})}
        return {}

    with (
        patch.object(client, "_list_objects", new_callable=AsyncMock, return_value=[]),
        patch.object(client, "_call", new_callable=AsyncMock) as mock_call,
        patch.object(
            client, "get_installed_packages", new_callable=AsyncMock, return_value=[]
        ),
    ):
        mock_call.side_effect = call_side_effect
        packages = await client.check_packages()

    assert packages.tailscale is False
    assert packages.timeout is True


@pytest.mark.parametrize("index", [29, 30])
async def test_ssh_detects_tailscale(index: int) -> None:
    """SSH probe: trailing indices 29/30."""
    client = SshClient(MagicMock(), MagicMock(), host=HOST, username="u", password="p")
    with (
        patch.object(client, "_exec", new_callable=AsyncMock) as mock_exec,
        patch.object(
            client, "get_installed_packages", new_callable=AsyncMock, return_value=[]
        ),
    ):
        mock_exec.return_value = _probe(31, {index})
        packages = await client.check_packages()

    assert packages.tailscale is True
    assert packages.snort is False


async def test_ssh_detects_tailscale_from_package_list() -> None:
    """SSH falls back to the installed package list."""
    client = SshClient(MagicMock(), MagicMock(), host=HOST, username="u", password="p")
    with (
        patch.object(client, "_exec", new_callable=AsyncMock) as mock_exec,
        patch.object(
            client,
            "get_installed_packages",
            new_callable=AsyncMock,
            return_value=["tailscale"],
        ),
    ):
        mock_exec.return_value = _probe(29, set())
        packages = await client.check_packages()

    assert packages.tailscale is True


@pytest.mark.parametrize("index", [27, 28])
async def test_luci_detects_tailscale(index: int) -> None:
    """LuCI-RPC probe: trailing indices 27/28."""
    client = LuciRpcClient(MagicMock(), MagicMock(), HOST, "user", "pass")
    with (
        patch.object(client, "_rpc_call", new_callable=AsyncMock) as mock_rpc,
        patch.object(
            client, "execute_command", new_callable=AsyncMock, return_value=""
        ),
        patch.object(
            client, "get_installed_packages", new_callable=AsyncMock, return_value=[]
        ),
    ):
        mock_rpc.return_value = _probe(29, {index})
        packages = await client.check_packages()

    assert packages.tailscale is True
    assert packages.snort is False
