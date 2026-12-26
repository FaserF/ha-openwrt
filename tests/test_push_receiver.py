"""Test the syslog and NetFlow receivers with real UDP packets."""

import asyncio
import contextlib
import socket
import struct
from collections.abc import Generator
from dataclasses import replace
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.openwrt import push_receiver
from custom_components.openwrt.push_receiver import (
    EVENT_NETFLOW_SUMMARY,
    EVENT_SYSLOG_EVENT,
    EVENT_SYSLOG_RECEIVED,
    OpenWrtPushManager,
    async_resolve_host,
)

WIFI = b"<29>Dec 12 10:57:33 ap1 hostapd: phy1-ap0: %s 02:00:00:00:00:0a auth_alg=open"
JOINED = WIFI % b"AP-STA-CONNECTED"
LEFT = WIFI % b"AP-STA-DISCONNECTED"
DHCP = (
    b"<30>Dec 12 10:57:33 router dnsmasq-dhcp[1]: "
    b"DHCPACK(br-lan) 192.0.2.%d 02:00:00:00:00:0a phone"
)
NOISE = b"<30>Dec 12 10:57:33 router crond[1]: USER root pid 1 cmd true"
NOW = datetime(2026, 12, 24, tzinfo=UTC)


@pytest.fixture(autouse=True)
def patches(socket_enabled: None) -> Generator[MagicMock]:
    """Keep the timer in the test's hands and record the repair issues."""
    with (
        patch.object(push_receiver, "async_track_time_interval"),
        patch.object(push_receiver, "async_create_receiver_port_repair") as create,
        patch.object(push_receiver, "async_delete_receiver_port_repair") as delete,
    ):
        yield MagicMock(create=create, delete=delete)


@pytest.fixture
def port() -> int:
    """Return a free UDP port."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def make_manager(entry_id: str = "one", **kwargs) -> OpenWrtPushManager:
    """Create a manager for a router at 127.0.0.1."""
    entry = MagicMock(entry_id=entry_id)
    return OpenWrtPushManager(
        **{"hass": MagicMock(), "entry": entry, "host": "127.0.0.1", **kwargs}
    )


@contextlib.asynccontextmanager
async def running(*managers: OpenWrtPushManager):
    """Start managers and stop them at the end."""
    for manager in managers:
        await manager.async_start()
    try:
        yield
    finally:
        for manager in managers:
            await manager.async_stop()


async def send(port: int, *packets: bytes, source: str = "127.0.0.1") -> None:
    """Send packets and wait until they are delivered."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind((source, 0))
        for packet in packets:
            sock.sendto(packet, ("127.0.0.1", port))
    await asyncio.sleep(0.4)


def fired(manager: OpenWrtPushManager, event_type: str) -> list[dict]:
    """Return the data of the events of one type."""
    calls = manager.hass.bus.async_fire.call_args_list
    return [call.args[1] for call in calls if call.args[0] == event_type]


def ipfix_packet() -> bytes:
    """Return an IPFIX message with a template and two flows."""
    fields = ((8, 4), (12, 4), (7, 2), (11, 2), (4, 1), (1, 4), (2, 4))
    template = struct.pack("!HH", 256, len(fields))
    template += b"".join(struct.pack("!HH", *item) for item in fields)
    flows = b"".join(
        socket.inet_aton("192.0.2.10")
        + socket.inet_aton("198.51.100.1")
        + struct.pack("!HHBII", 50000, 443, protocol, size, 10)
        for protocol, size in ((6, 1000), (17, 500))
    )
    body = struct.pack("!HH", 2, 4 + len(template)) + template
    body += struct.pack("!HH", 256, 4 + len(flows)) + flows
    now = int(datetime.now(UTC).timestamp())
    return struct.pack("!HHIII", 10, 16 + len(body), now, 0, 1) + body


async def test_nothing_listens_by_default() -> None:
    """Both receivers are opt-in."""
    manager = make_manager()
    async with running(manager):
        assert not manager._handles
        push_receiver.async_track_time_interval.assert_not_called()


async def test_only_meaningful_lines_fire_events(port: int) -> None:
    """A client joining and leaving fires, an ordinary line does not."""
    manager = make_manager(enable_syslog=True, syslog_port=port)
    async with running(manager):
        await send(port, NOISE, JOINED, NOISE, LEFT)
    events = fired(manager, EVENT_SYSLOG_EVENT)
    assert [(e["type"], e["state"]) for e in events] == [
        ("wifi_client", "connected"),
        ("wifi_client", "disconnected"),
    ]
    assert events[1]["previous_state"] == "connected"
    assert events[0]["client_mac"] == "02:00:00:00:00:0a"
    assert events[0]["interface"] == "phy1-ap0"
    assert events[0]["entry_id"] == "one"
    assert events[0]["source_ip"] == "127.0.0.1"
    assert not fired(manager, EVENT_SYSLOG_RECEIVED)
    assert manager.syslog_count == 4
    assert manager.syslog_events == 2


async def test_dhcp_lease_fires_only_for_a_new_address(port: int) -> None:
    """Renewals of the same address stay quiet."""
    manager = make_manager(enable_syslog=True, syslog_port=port)
    async with running(manager):
        await send(port, DHCP % 10, DHCP % 10, DHCP % 11)
    events = fired(manager, EVENT_SYSLOG_EVENT)
    assert [(e["type"], e["state"]) for e in events] == [
        ("dhcp_lease", "192.0.2.10"),
        ("dhcp_lease", "192.0.2.11"),
    ]
    assert events[0]["client_name"] == "phone"


async def test_dhcp_renewal_stays_quiet_after_the_cooldown(port: int) -> None:
    """The rule reports an unchanged state again after a day, the event does not."""
    rule = replace(push_receiver.DHCP_LEASE_RULE, cooldown=0)
    with patch.object(push_receiver, "EVENT_RULES", (rule,)):
        manager = make_manager(enable_syslog=True, syslog_port=port)
    async with running(manager):
        await send(port, DHCP % 10, DHCP % 10, DHCP % 11, DHCP % 11)
    events = fired(manager, EVENT_SYSLOG_EVENT)
    assert [e["state"] for e in events] == ["192.0.2.10", "192.0.2.11"]
    assert manager.syslog_events == 2


async def test_every_line_fires_when_asked_for(port: int) -> None:
    """The opt-in event keeps the shape it had, also without a priority."""
    manager = make_manager(
        enable_syslog=True, syslog_port=port, syslog_all_messages=True
    )
    async with running(manager):
        await send(port, NOISE, b"no priority")
    assert fired(manager, EVENT_SYSLOG_RECEIVED) == [
        {
            "entry_id": "one",
            "source_ip": "127.0.0.1",
            "priority": 30,
            "facility": 3,
            "severity": 6,
            "message": NOISE[4:].decode(),
        },
        {
            "entry_id": "one",
            "source_ip": "127.0.0.1",
            "priority": None,
            "facility": None,
            "severity": None,
            "message": "no priority",
        },
    ]


async def test_two_routers_share_a_port(port: int, patches: MagicMock) -> None:
    """Each entry gets only the messages of its own router."""
    one = make_manager("one", enable_syslog=True, syslog_port=port)
    two = make_manager("two", enable_syslog=True, syslog_port=port, host="127.0.0.2")
    async with running(one, two):
        await send(port, JOINED)
        await send(port, JOINED, LEFT, source="127.0.0.2")
        await send(port, JOINED, source="127.0.0.3")
    assert (one.syslog_count, two.syslog_count) == (1, 2)
    patches.create.assert_not_called()


async def test_ipfix_flows_are_counted_and_summed_up(port: int) -> None:
    """One event a minute carries the decoded traffic, none without traffic."""
    manager = make_manager(enable_netflow=True, netflow_port=port)
    async with running(manager):
        await send(port, ipfix_packet())
        assert manager.netflow_flows == 2
        assert not fired(manager, EVENT_NETFLOW_SUMMARY)
        await manager._async_update(NOW)
        await manager._async_update(NOW)
    (event,) = fired(manager, EVENT_NETFLOW_SUMMARY)
    assert event["versions"] == [10]
    assert (event["flows"], event["packets"], event["bytes"]) == (2, 20, 1500)
    assert event["protocols"] == {
        "TCP": {"flows": 1, "bytes": 1000},
        "UDP": {"flows": 1, "bytes": 500},
    }


async def test_stop_reports_the_started_minute(port: int) -> None:
    """An unload loses no flows, also not those still on their way."""
    manager = make_manager(enable_netflow=True, netflow_port=port)
    async with running(manager):
        await send(port, ipfix_packet())
        assert not fired(manager, EVENT_NETFLOW_SUMMARY)
    (event,) = fired(manager, EVENT_NETFLOW_SUMMARY)
    assert event["flows"] == 2


async def test_busy_port_raises_an_issue_and_recovers(
    port: int, patches: MagicMock
) -> None:
    """The user sees why nothing arrives, and the next minute tries again."""
    manager = make_manager(enable_netflow=True, netflow_port=port)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as other:
        other.bind(("0.0.0.0", port))
        await manager.async_start()
        patches.create.assert_called_once()
        assert patches.create.call_args.args[2:4] == ("netflow", port)
        assert manager.diagnostics()["netflow"]["listening"] is False
    await manager._async_update(NOW)
    patches.delete.assert_called_once_with(manager.hass, manager.entry, "netflow")
    assert manager.diagnostics()["netflow"]["health"] == "ok"
    await manager.async_stop()


async def test_port_is_free_after_stop(port: int) -> None:
    """Nothing opens the port again, not even an update that still runs."""
    manager = make_manager(enable_syslog=True, syslog_port=port)
    await manager.async_start()
    await manager.async_stop()
    await manager._async_update(NOW)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("0.0.0.0", port))


async def test_unresolved_host_accepts_nobody(port: int) -> None:
    """A router configured by name is resolved, and its address followed."""
    manager = make_manager(enable_syslog=True, syslog_port=port, host="router.lan")
    with patch.object(push_receiver, "async_resolve_host", AsyncMock()) as resolve:
        resolve.return_value = ()
        async with running(manager):
            await send(port, JOINED)
            assert manager.syslog_count == 0
            resolve.return_value = ("127.0.0.1",)
            await manager._async_update(NOW)
            await send(port, JOINED)
            assert manager.syslog_count == 1
            resolve.return_value = ("127.0.0.2",)
            await manager._async_update(NOW)
            await send(port, LEFT)
            assert manager.syslog_count == 1
            # A name server that is away for a moment changes nothing
            resolve.return_value = ()
            await manager._async_update(NOW)
            await send(port, LEFT, source="127.0.0.2")
            assert manager.syslog_count == 2


async def test_resolve_host() -> None:
    """Addresses are taken as they are, names are looked up."""
    assert await async_resolve_host(" 192.0.2.1 ") == ("192.0.2.1",)
    assert await async_resolve_host("[2001:db8::1]") == ("2001:db8::1",)
    loop = asyncio.get_running_loop()
    found = [(2, 2, 17, "", ("192.0.2.1", 0)), (2, 2, 17, "", ("192.0.2.1", 0))]
    with patch.object(loop, "getaddrinfo", AsyncMock(return_value=found)):
        assert await async_resolve_host("router.lan") == ("192.0.2.1",)
    with patch.object(loop, "getaddrinfo", AsyncMock(side_effect=socket.gaierror)):
        assert await async_resolve_host("router.lan") == ()
