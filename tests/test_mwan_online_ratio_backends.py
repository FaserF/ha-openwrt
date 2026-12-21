"""Tests for MWAN3 backend counters, ratio sensor, and get_all_data caching."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.openwrt.api.base import (
    MwanPolicy,
    MwanStatus,
    OpenWrtData,
    OpenWrtPackages,
)
from custom_components.openwrt.api.luci_rpc import LuciRpcClient
from custom_components.openwrt.api.ssh import SshClient
from custom_components.openwrt.api.ubus import UbusClient, UbusTimeoutError
from custom_components.openwrt.sensor import _create_mwan_sensors

# The reply of "ubus call mwan3 status": every backend reads this structure.
MWAN_REPLY = {
    "interfaces": {
        "wan": {"status": "online", "online": 55090, "offline": 0, "uptime": 61245},
        "backup": {
            "status": "offline",
            "online": 0,
            "offline": 42,
            "uptime": 61226,
        },
    }
}


async def test_ubus_mwan_status_passes_the_state_counters_through() -> None:
    """Both stamps reach the coordinator: exactly one of them is non-zero."""
    client = UbusClient(
        MagicMock(),
        MagicMock(),
        host="192.168.1.1",
        username="ha-user",
        password="password",
    )
    client._session_id = "test_token"

    with patch.object(client, "_call", new_callable=AsyncMock, return_value=MWAN_REPLY):
        statuses_list, _ = await client.get_mwan_status()
        statuses_dict = {m.interface_name: m for m in statuses_list}

    assert (statuses_dict["wan"].online, statuses_dict["wan"].offline) == (55090, 0)
    assert (statuses_dict["backup"].online, statuses_dict["backup"].offline) == (0, 42)


@pytest.mark.parametrize(
    ("client_class", "runner"),
    [(LuciRpcClient, "execute_command"), (SshClient, "_exec")],
)
async def test_shell_backends_pass_the_state_counters_through(
    client_class: type[LuciRpcClient] | type[SshClient], runner: str
) -> None:
    """LuCI RPC and SSH read the same reply, so the ratio works there too."""
    client = client_class(
        MagicMock(),
        MagicMock(),
        host="192.168.1.1",
        username="root",
        password="password",
    )

    with patch.object(
        client, runner, new_callable=AsyncMock, return_value=json.dumps(MWAN_REPLY)
    ):
        statuses_list, _ = await client.get_mwan_status()
        statuses_dict = {m.interface_name: m for m in statuses_list}

    assert (statuses_dict["wan"].online, statuses_dict["wan"].offline) == (55090, 0)
    assert (statuses_dict["backup"].online, statuses_dict["backup"].offline) == (0, 42)


def test_ratio_sensor_reports_the_boot_ratio_and_its_window() -> None:
    """The sensor shows the ratio in percent and the window it covers."""
    coverage = datetime(2026, 10, 3, 3, 17, 0, tzinfo=UTC)
    data = OpenWrtData()
    data.mwan_status = [
        MwanStatus(
            interface_name="wan", boot_online_ratio=0.98579, coverage_start=coverage
        ),
        MwanStatus(interface_name="backup"),
    ]
    coordinator = MagicMock()
    coordinator.data = data
    entry = MagicMock()
    entry.entry_id = "test"

    sensors = {
        sensor.entity_description.key: sensor
        for iface in ("wan", "backup")
        for sensor in _create_mwan_sensors(coordinator, entry, iface)
    }
    wan = sensors["mwan_wan_ratio"]
    backup = sensors["mwan_backup_ratio"]

    assert wan.native_value == pytest.approx(98.579)
    assert wan.extra_state_attributes == {"coverage_start": coverage.isoformat()}
    # No window yet: unknown rather than a misleading 0 %.
    assert backup.native_value is None
    assert backup.extra_state_attributes == {"coverage_start": None}


def _mock_fetchers(client: UbusClient) -> None:
    """Stub every fetch get_all_data makes, so only the MWAN path matters."""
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
        "get_vpn_status",
        "get_wifi_credentials",
        "get_dhcp_leases",
        "get_lldp_neighbors",
        "get_upnp_mappings",
    ):
        setattr(client, name, AsyncMock(return_value=[]))
    object.__setattr__(client, "get_local_macs", AsyncMock(return_value=set()))
    object.__setattr__(client, "get_local_ips", AsyncMock(return_value=set()))
    object.__setattr__(
        client, "check_packages", AsyncMock(return_value=OpenWrtPackages(mwan3=True))
    )
    object.__setattr__(client, "check_permissions", AsyncMock())
    object.__setattr__(client, "is_reboot_required", AsyncMock(return_value=False))
    object.__setattr__(client, "_call", AsyncMock(return_value={}))
    object.__setattr__(client, "execute_command", AsyncMock(return_value=""))
    object.__setattr__(client, "read_file", AsyncMock(return_value=None))


async def test_fresh_mwan_status_is_not_replaced_by_the_medium_cache() -> None:
    """MWAN status is fetched on every update; a cached copy must not win.

    The medium tier caches its results for 180 s and restores them on the
    updates in between. MWAN status used to be part of that cache, so every
    fresh fetch was overwritten again until the next medium poll.
    """
    client = UbusClient(
        MagicMock(),
        MagicMock(),
        host="192.168.1.1",
        username="ha-user",
        password="password",
    )
    _mock_fetchers(client)
    first: tuple[list[MwanStatus], list[MwanPolicy]] = (
        [MwanStatus(interface_name="wan", status="online", uptime=100, online=100)],
        [],
    )
    second: tuple[list[MwanStatus], list[MwanPolicy]] = (
        [MwanStatus(interface_name="wan", status="offline", uptime=160, offline=5)],
        [],
    )
    object.__setattr__(
        client, "get_mwan_status", AsyncMock(side_effect=[first, second])
    )
    client.coordinator = MagicMock()
    client.coordinator.data = OpenWrtData()

    await client.get_all_data()  # first update: every tier runs, medium data cached
    data = await client.get_all_data()  # next update: fast tier only

    assert data.mwan_status is second[0]
    assert data.mwan_status[0].status == "offline"


async def test_failed_mwan_query_keeps_the_previous_status() -> None:
    """A failed ubus query must not read as "no MWAN interfaces".

    An empty list would turn the MWAN online binary sensor off and the ratio
    unknown until the next update, as if the uplink had failed.
    """
    client = UbusClient(
        MagicMock(),
        MagicMock(),
        host="192.168.1.1",
        username="ha-user",
        password="password",
    )
    _mock_fetchers(client)
    replies: list[Any] = [
        {"interfaces": {"wan": {"status": "online", "online": 100, "uptime": 100}}},
        UbusTimeoutError("mwan3 status timed out"),
    ]

    async def _call(obj: str, method: str, *args: Any, **kwargs: Any) -> Any:
        if (obj, method) != ("mwan3", "status"):
            return {}
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    object.__setattr__(client, "_call", AsyncMock(side_effect=_call))
    client.coordinator = MagicMock()
    client.coordinator.data = OpenWrtData()

    client.coordinator.data = await client.get_all_data()
    previous = client.coordinator.data.mwan_status
    data = await client.get_all_data()

    assert not replies
    assert data.mwan_status is previous
    assert data.mwan_status[0].status == "online"


async def test_rejected_login_is_raised() -> None:
    """A rejected login is raised instead of keeping the previous data."""
    from custom_components.openwrt.api.ubus import UbusAuthError

    client = UbusClient(
        MagicMock(), MagicMock(), host="192.0.2.1", username="u", password="p"
    )
    _mock_fetchers(client)
    object.__setattr__(
        client, "get_system_resources", AsyncMock(side_effect=UbusAuthError("no"))
    )
    client.coordinator = MagicMock()
    client.coordinator.data = OpenWrtData()

    with pytest.raises(UbusAuthError):
        await client.get_all_data()
