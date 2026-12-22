"""Optional UDP push receiver for OpenWrt syslog and NetFlow/IPFIX streams."""

from __future__ import annotations

import asyncio
import logging
import re
import struct
from collections import deque
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from .const import DOMAIN

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)
_SYSLOG_PRI_RE = re.compile(r"^<(\d{1,3})>(.*)$")

EVENT_SYSLOG_RECEIVED = f"{DOMAIN}_syslog_received"
EVENT_NETFLOW_RECEIVED = f"{DOMAIN}_netflow_received"


def parse_syslog_packet(data: bytes) -> dict[str, Any]:
    """Parse an RFC 3164/5424 syslog UDP datagram."""
    text = data.decode("utf-8", errors="replace").strip("\x00\r\n ")
    priority: int | None = None
    facility: int | None = None
    severity: int | None = None
    body = text
    if match := _SYSLOG_PRI_RE.match(text):
        priority = int(match.group(1))
        facility = priority >> 3
        severity = priority & 0x07
        body = match.group(2).strip()
    return {
        "priority": priority,
        "facility": facility,
        "severity": severity,
        "message": body,
    }


def parse_netflow_header(data: bytes) -> dict[str, Any] | None:
    """Parse a NetFlow v5/v9 or IPFIX (v10) packet header."""
    if len(data) < 4:
        return None
    version, count_or_len = struct.unpack("!HH", data[:4])
    if version not in (5, 9, 10):
        return None
    # In IPFIX (v10) the second header field is message length in bytes, not flow count.
    count = 0 if version == 10 else count_or_len
    return {"version": version, "count": count, "bytes": len(data)}


class _SyslogProtocol(asyncio.DatagramProtocol):
    def __init__(self, manager: OpenWrtPushManager) -> None:
        self._manager = manager

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        self._manager.handle_syslog(data, addr[0])


class _NetFlowProtocol(asyncio.DatagramProtocol):
    def __init__(self, manager: OpenWrtPushManager) -> None:
        self._manager = manager

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        self._manager.handle_netflow(data, addr[0])


@dataclass
class OpenWrtPushManager:
    """Manage optional syslog and NetFlow UDP receivers for a router entry."""

    hass: HomeAssistant
    entry_id: str
    enable_syslog: bool = False
    syslog_port: int = 5514
    enable_netflow: bool = False
    netflow_port: int = 2055
    allowed_source_ip: str | None = None
    syslog_count: int = 0
    netflow_packets: int = 0
    netflow_flows: int = 0
    recent_syslog: deque[dict[str, Any]] = field(
        default_factory=lambda: deque(maxlen=100)
    )
    _syslog_transport: asyncio.DatagramTransport | None = field(
        default=None, init=False, repr=False
    )
    _netflow_transport: asyncio.DatagramTransport | None = field(
        default=None, init=False, repr=False
    )

    async def async_start(self) -> None:
        """Start enabled UDP listeners."""
        loop = asyncio.get_running_loop()
        if self.enable_syslog:
            try:
                transport, _ = await loop.create_datagram_endpoint(
                    lambda: _SyslogProtocol(self),
                    local_addr=("0.0.0.0", self.syslog_port),
                )
                self._syslog_transport = transport
                _LOGGER.info(
                    "OpenWrt syslog receiver listening on UDP port %s", self.syslog_port
                )
            except OSError as err:
                _LOGGER.warning(
                    "Failed to bind OpenWrt syslog UDP port %s: %s",
                    self.syslog_port,
                    err,
                )

        if self.enable_netflow:
            try:
                transport, _ = await loop.create_datagram_endpoint(
                    lambda: _NetFlowProtocol(self),
                    local_addr=("0.0.0.0", self.netflow_port),
                )
                self._netflow_transport = transport
                _LOGGER.info(
                    "OpenWrt NetFlow receiver listening on UDP port %s",
                    self.netflow_port,
                )
            except OSError as err:
                _LOGGER.warning(
                    "Failed to bind OpenWrt NetFlow UDP port %s: %s",
                    self.netflow_port,
                    err,
                )

    async def async_stop(self) -> None:
        """Close active UDP listeners."""
        if self._syslog_transport is not None:
            self._syslog_transport.close()
            self._syslog_transport = None
        if self._netflow_transport is not None:
            self._netflow_transport.close()
            self._netflow_transport = None

    def _is_source_allowed(self, source_ip: str) -> bool:
        """Return True when source_ip matches the optional router allowlist."""
        if not self.allowed_source_ip:
            return True
        return source_ip == self.allowed_source_ip

    def handle_syslog(self, data: bytes, source_ip: str) -> None:
        """Process an incoming syslog datagram."""
        if not self._is_source_allowed(source_ip):
            return
        parsed = parse_syslog_packet(data)
        self.syslog_count += 1
        payload = {"entry_id": self.entry_id, "source_ip": source_ip, **parsed}
        self.recent_syslog.append(payload)
        self.hass.bus.async_fire(EVENT_SYSLOG_RECEIVED, payload)

    def handle_netflow(self, data: bytes, source_ip: str) -> None:
        """Process an incoming NetFlow/IPFIX datagram."""
        if not self._is_source_allowed(source_ip):
            return
        parsed = parse_netflow_header(data)
        if parsed is None:
            return
        self.netflow_packets += 1
        self.netflow_flows += parsed["count"]
        payload = {"entry_id": self.entry_id, "source_ip": source_ip, **parsed}
        self.hass.bus.async_fire(EVENT_NETFLOW_RECEIVED, payload)
