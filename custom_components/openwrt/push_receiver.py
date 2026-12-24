"""Optional UDP push receiver for OpenWrt syslog and NetFlow/IPFIX streams.

The sockets belong to aio-syslog-netflow: entries and other integrations that
use the library share one port, and each gets only what its own router sends.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import re
import socket
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Final

import aio_syslog_netflow as asnf
from aio_syslog_netflow import parsers
from homeassistant.helpers.event import async_track_time_interval

from .const import DOMAIN
from .repairs import (
    async_create_receiver_port_repair,
    async_delete_receiver_port_repair,
)

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import CALLBACK_TYPE, HomeAssistant

_LOGGER = logging.getLogger(__name__)

# One per syslog line; only fired when the user asks for every line.
EVENT_SYSLOG_RECEIVED: Final = f"{DOMAIN}_syslog_received"
# A line that means something: a client joined, a login, an interface went down.
EVENT_SYSLOG_EVENT: Final = f"{DOMAIN}_syslog_event"
# The router's traffic of the last minute.
EVENT_NETFLOW_SUMMARY: Final = f"{DOMAIN}_netflow_summary"

SYSLOG: Final = "syslog"
NETFLOW: Final = "netflow"

UPDATE_INTERVAL: Final = timedelta(minutes=1)
# A name that does not resolve must not hold up the setup of the entry.
RESOLVE_TIMEOUT: Final = 10
MAX_EVENT_MESSAGE: Final = 500

# What an event says beyond its type. The rest of a line stays in "message".
EVENT_FIELDS: Final = (
    "client_mac",
    "client_ip",
    "client_name",
    "interface",
    "user",
    "src_ip",
    "vpn",
    "tunnel",
    "reason",
    "process",
)
PROTOCOL_NAMES: Final = {
    1: "ICMP",
    2: "IGMP",
    6: "TCP",
    17: "UDP",
    47: "GRE",
    50: "ESP",
    58: "ICMPv6",
}

# A client got an address it did not have before. The rule reports a renewal of
# the same address again after the cooldown; _fire_syslog_events leaves it out.
DHCP_LEASE_RULE: Final = asnf.EventRule(
    "dhcp_lease",
    match={"event": "DHCPACK", "client_ip": re.compile(".")},
    key="client_mac",
    state="client_ip",
    cooldown=86400,
    max_per_minute=60,
)
EVENT_RULES: Final = (*parsers.OPENWRT.rules, DHCP_LEASE_RULE)


async def async_resolve_host(host: str) -> tuple[str, ...]:
    """Return the addresses of a configured host, none if it does not resolve."""
    host = host.strip().strip("[]")
    try:
        return (str(ipaddress.ip_address(host)),)
    except ValueError:
        pass
    try:
        async with asyncio.timeout(RESOLVE_TIMEOUT):
            found = await asyncio.get_running_loop().getaddrinfo(
                host, None, type=socket.SOCK_DGRAM
            )
    except (OSError, UnicodeError) as err:  # TimeoutError is an OSError
        _LOGGER.debug("Could not resolve %s: %s", host, err)
        return ()
    return tuple(sorted({str(info[4][0]) for info in found}))


@dataclass
class OpenWrtPushManager:
    """Manage optional syslog and NetFlow UDP receivers for a router entry."""

    hass: HomeAssistant
    entry: ConfigEntry
    host: str
    enable_syslog: bool = False
    syslog_port: int = 5514
    syslog_all_messages: bool = False
    enable_netflow: bool = False
    netflow_port: int = 2055
    syslog_count: int = 0
    syslog_events: int = 0
    netflow_flows: int = 0
    _sources: tuple[str, ...] = field(default=(), init=False, repr=False)
    _handles: dict[str, asnf.SubscriptionHandle] = field(
        default_factory=dict, init=False, repr=False
    )
    _errors: dict[str, str] = field(default_factory=dict, init=False, repr=False)
    _detector: asnf.EventDetector = field(init=False, repr=False)
    _flows: asnf.FlowAggregator = field(
        default_factory=asnf.FlowAggregator, init=False, repr=False
    )
    _netflow_versions: set[int] = field(default_factory=set, init=False, repr=False)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, init=False, repr=False)
    _unsub_timer: CALLBACK_TYPE | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        """Set up the rules that pick the lines worth an event."""
        self._detector = asnf.EventDetector(EVENT_RULES)

    @property
    def _ports(self) -> dict[str, int]:
        """The enabled receivers and their ports."""
        ports = {}
        if self.enable_syslog:
            ports[SYSLOG] = self.syslog_port
        if self.enable_netflow:
            ports[NETFLOW] = self.netflow_port
        return ports

    async def async_start(self) -> None:
        """Start enabled UDP listeners."""
        if not self._ports:
            return
        self._unsub_timer = async_track_time_interval(
            self.hass, self._async_update, UPDATE_INTERVAL
        )
        async with self._lock:
            await self._async_connect()

    async def async_stop(self, _: Any = None) -> None:
        """Close active UDP listeners."""
        if self._unsub_timer is not None:
            self._unsub_timer()
            self._unsub_timer = None
        async with self._lock:
            while self._handles:
                await self._handles.popitem()[1].close()
            # Closing delivered what was still queued: report the started minute.
            self._fire_netflow_summary()
            for kind in self._errors:
                async_delete_receiver_port_repair(self.hass, self.entry, kind)
            self._errors.clear()

    async def _async_update(self, _now: datetime) -> None:
        """Report the last minute, follow a changed address, retry a busy port."""
        self._fire_syslog_events(self._detector.due())
        self._detector.prune()
        self._fire_netflow_summary()
        async with self._lock:
            # Stopped while this waited for the lock: open nothing any more.
            if self._unsub_timer is not None:
                await self._async_connect()

    async def _async_connect(self) -> None:
        """Listen on every enabled port for the router's current addresses."""
        sources = await async_resolve_host(self.host)
        if not sources:
            # Accept nobody rather than everybody. A known address stays in use.
            if not self._sources:
                _LOGGER.warning(
                    "Cannot resolve %s: its syslog and NetFlow messages are not"
                    " accepted until the name resolves",
                    self.host,
                )
        elif sources != self._sources:
            self._sources = sources
            for kind, handle in self._handles.items():
                handle.update(self._subscription(kind))
        if not self._sources:
            return
        for kind, port in self._ports.items():
            if kind not in self._handles:
                await self._async_subscribe(kind, port)

    async def _async_subscribe(self, kind: str, port: int) -> None:
        """Open one port, or tell the user why it cannot be opened."""
        try:
            self._handles[kind] = await asnf.get_hub().subscribe(
                asnf.ListenerSpec(asnf.Transport.UDP, port, asnf.Payload(kind)),
                self._subscription(kind),
            )
        except asnf.AioSyslogNetflowError as err:
            if self._errors.get(kind) != str(err):
                _LOGGER.warning(
                    "Cannot receive %s from %s on UDP port %s: %s",
                    kind,
                    self.host,
                    port,
                    err,
                )
            self._errors[kind] = str(err)
            async_create_receiver_port_repair(
                self.hass, self.entry, kind, port, str(err)
            )
            return
        if self._errors.pop(kind, None) is not None:
            async_delete_receiver_port_repair(self.hass, self.entry, kind)
        _LOGGER.info("Receiving %s from %s on UDP port %s", kind, self.host, port)

    def _subscription(self, kind: str) -> asnf.Subscription:
        """What this entry wants from a port: its own router's messages."""
        owner = f"{DOMAIN}.{self.entry.entry_id}"
        if kind == NETFLOW:
            return asnf.Subscription(
                owner,
                self._sources,
                on_flows=self._on_flows,
                netflow=asnf.NetFlowFilter([5, 9, 10]),
            )
        return asnf.Subscription(
            owner,
            self._sources,
            self._on_syslog,
            include_no_pri=True,
            keep_raw=self.syslog_all_messages,
            # Shown to people: no terminal escapes or invisible characters.
            strip_control=True,
            parser=parsers.OPENWRT,
        )

    def _on_syslog(self, batch: asnf.Batch) -> None:
        """Process a batch of syslog messages, at most ten times a second."""
        self.syslog_count += len(batch.messages)
        if self.syslog_all_messages:
            for message in batch.messages:
                self._fire_syslog_message(message)
        self._fire_syslog_events(self._detector.feed(batch))

    def _fire_syslog_message(self, message: asnf.SyslogMessage) -> None:
        """Fire the opt-in event for a single line."""
        facility, severity = message.facility, message.severity
        priority: int | None = None
        if facility is not None and severity is not None:
            priority = int(facility) * 8 + int(severity)
        self.hass.bus.async_fire(
            EVENT_SYSLOG_RECEIVED,
            {
                "entry_id": self.entry.entry_id,
                "source_ip": message.source,
                "priority": priority,
                "facility": None if facility is None else int(facility),
                "severity": None if severity is None else int(severity),
                "message": message.msg if message.raw is None else message.raw,
            },
        )

    def _fire_syslog_events(self, events: Iterable[asnf.Event]) -> None:
        """Fire what the rules found."""
        for event in events:
            if event.rule == DHCP_LEASE_RULE.name and event.state == event.previous:
                continue
            self.syslog_events += 1
            sample = event.sample
            self.hass.bus.async_fire(
                EVENT_SYSLOG_EVENT,
                {
                    "entry_id": self.entry.entry_id,
                    "source_ip": sample.source,
                    "type": event.rule,
                    "state": event.state,
                    "previous_state": event.previous,
                    "count": event.count,
                    # Text a stranger chose may have shaped this line.
                    "ambiguous": event.ambiguous,
                    **{
                        name: sample.fields[name]
                        for name in EVENT_FIELDS
                        if name in sample.fields
                    },
                    "message": sample.msg[:MAX_EVENT_MESSAGE],
                },
            )

    def _on_flows(self, batch: asnf.FlowBatch) -> None:
        """Add a batch of flows to the current minute."""
        self.netflow_flows += len(batch.flows)
        self._netflow_versions.update(flow.version for flow in batch.flows)
        self._flows.add(batch)

    def _fire_netflow_summary(self) -> None:
        """Fire one event for the current window, if the router reported traffic."""
        summary = self._flows.rotate()
        versions = sorted(self._netflow_versions)
        self._netflow_versions.clear()
        if not summary.total.flows:
            return
        self.hass.bus.async_fire(
            EVENT_NETFLOW_SUMMARY,
            {
                "entry_id": self.entry.entry_id,
                "versions": versions,
                "seconds": round(summary.end - summary.start),
                "flows": summary.total.flows,
                "packets": summary.total.packets,
                "bytes": summary.total.bytes,
                "missing_flows": sum(summary.missing.values()),
                "protocols": {
                    PROTOCOL_NAMES.get(item.protocol, str(item.protocol)): {
                        "flows": item.flows,
                        "bytes": item.bytes,
                    }
                    for item in summary.protocols
                },
            },
        )

    def diagnostics(self) -> dict[str, Any]:
        """Return counters and health of the receivers, without addresses."""
        result: dict[str, Any] = {
            "syslog_messages": self.syslog_count,
            "syslog_events": self.syslog_events,
            "netflow_flows": self.netflow_flows,
        }
        for kind, port in self._ports.items():
            handle = self._handles.get(kind)
            result[kind] = {"port": port, "listening": handle is not None}
            if handle is not None:
                health = handle.health()
                result[kind]["health"] = str(health.status)
                result[kind]["problems"] = {
                    str(problem): count for problem, count in health.problems.items()
                }
                result[kind]["stats"] = handle.stats()
            elif kind in self._errors:
                result[kind]["error"] = self._errors[kind]
        return result
