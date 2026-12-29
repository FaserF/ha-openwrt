"""Central device identity, MAC merging, auto-naming, and router peer helpers.

Zero external runtime dependencies so this module can be synced directly into
``custom_components/<domain>/`` from ``FaserF/repo-template``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

ROUTER_PEERS_DATA_KEY = "faserf_router_peers"
CONNECTION_NETWORK_MAC = "mac"

_HEX_CLEAN_RE = re.compile(r"[^0-9a-fA-F]")
_CHANNEL_LABELS: dict[str, str] = {
    "local": "Local Add-on",
    "edge": "Edge Add-on",
    "stable": "Add-on",
    "probe": "Add-on",
}


def normalize_mac(mac: str | None) -> str | None:
    """Normalize a MAC address to lowercase colon-separated format (``aa:bb:cc:dd:ee:ff``)."""
    if not mac or not isinstance(mac, str):
        return None
    cleaned = _HEX_CLEAN_RE.sub("", mac).lower()
    if len(cleaned) != 12:
        return None
    return ":".join(cleaned[i : i + 2] for i in range(0, 12, 2))


def mac_connection(mac: str | None) -> tuple[str, str] | None:
    """Return a Home Assistant ``(CONNECTION_NETWORK_MAC, mac)`` tuple if valid."""
    normalized = normalize_mac(mac)
    if normalized is None:
        return None
    return (CONNECTION_NETWORK_MAC, normalized)


def build_merged_device_info(
    *,
    domain: str,
    identifier: str,
    name: str,
    mac: str | None = None,
    macs: list[str] | tuple[str, ...] | set[str] | None = None,
    extra_connections: set[tuple[str, str]] | None = None,
    manufacturer: str = "FaserF",
    model: str | None = None,
    sw_version: str | None = None,
    configuration_url: str | None = None,
    docs_url: str | None = None,
    panel_url_path: str | None = None,
    config_entry_id: str | None = None,
    panel_tab: str = "settings",
    via_device: tuple[str, str] | None = None,
    entry_type: Any = None,
) -> dict[str, Any]:
    """Build DeviceInfo with normalized MAC connections for cross-integration merging."""
    info: dict[str, Any] = {
        "identifiers": {(domain, identifier)},
        "name": name,
        "manufacturer": manufacturer,
    }
    if model:
        info["model"] = model
    if sw_version:
        info["sw_version"] = sw_version
    url = configuration_url or docs_url
    if url:
        info["configuration_url"] = url
    if entry_type is not None:
        info["entry_type"] = entry_type
    connections: set[tuple[str, str]] = set(extra_connections or ())
    if mac:
        conn = mac_connection(mac)
        if conn is not None:
            connections.add(conn)
    for item in macs or ():
        conn = mac_connection(item)
        if conn is not None:
            connections.add(conn)
    if connections:
        info["connections"] = connections
    if via_device is not None:
        info["via_device"] = via_device
    return info


def _short_host_label(host_or_url: str) -> str:
    """Extract a concise display label from a hostname, IP, or URL."""
    raw = host_or_url.strip()
    if not raw:
        return ""
    if "://" in raw:
        parsed = urlparse(raw)
        host = (parsed.hostname or "").strip()
    else:
        host = raw.split("/", 1)[0].strip()
        if host.count(":") == 1:
            host = host.split(":", 1)[0].strip()
    if not host:
        return ""
    # Keep IPv4/IPv6 addresses verbatim; shorten FQDN to its first DNS label.
    if all(ch.isdigit() or ch == "." for ch in host) or ":" in host:
        return host
    return host.split(".", 1)[0]


def format_instance_title(
    brand: str,
    *,
    host: str | None = None,
    addon_slug: str | None = None,
    channel: str | None = None,
    custom_name: str | None = None,
    force_suffix: bool = False,
) -> str:
    """Format a clear, non-ambiguous config-entry title while honoring custom names.

    Order of precedence:
    1. Explicit ``custom_name`` supplied by the user.
    2. ``<Brand> (<channel label>)`` when ``addon_slug`` or ``channel`` is present.
    3. ``<Brand> (<short_host>)`` when ``force_suffix=True`` and ``host`` is set.
    4. Plain ``<Brand>``.
    """
    base = brand.strip()
    if custom_name and custom_name.strip():
        return custom_name.strip()
    if channel and channel.strip().lower() in _CHANNEL_LABELS:
        return f"{base} ({_CHANNEL_LABELS[channel.strip().lower()]})"
    if addon_slug and addon_slug.strip():
        slug = addon_slug.strip().lower()
        if slug.endswith(("-edge", "_edge")):
            return f"{base} (Edge Add-on)"
        if slug.startswith(("local_", "local-")):
            return f"{base} (Local Add-on)"
        if host:
            label = _short_host_label(host)
            if label:
                return f"{base} (Add-on · {label})"
        return f"{base} (Add-on)"
    if force_suffix and host:
        label = _short_host_label(host)
        if label:
            return f"{base} ({label})"
    return base


def should_upgrade_legacy_title(
    current_title: str | None,
    brand: str,
    expected_title: str,
) -> bool:
    """Return True when an ambiguous default title should auto-upgrade to ``expected_title``."""
    if not expected_title or not expected_title.strip():
        return False
    cur = (current_title or "").strip()
    base = brand.strip()
    if not cur:
        return True
    if cur == expected_title:
        return False
    return cur.lower() == base.lower()


@dataclass(slots=True)
class RouterPeerState:
    """Runtime metadata published by a router integration (OpenWrt, Speedport, Fritz)."""

    domain: str
    entry_id: str
    role: str  # "primary_lan_tracker" | "wan_peer"
    owned_macs: set[str] = field(default_factory=set)
    hostnames: dict[str, str] = field(default_factory=dict)
    wan_info: dict[str, Any] = field(default_factory=dict)


class RouterPeerBridge:
    """Lightweight in-process coordination hub shared via ``hass.data``."""

    @staticmethod
    def _store(hass: Any) -> dict[str, RouterPeerState]:
        data = getattr(hass, "data", None)
        if not isinstance(data, dict):
            return {}
        return data.setdefault(ROUTER_PEERS_DATA_KEY, {})

    @classmethod
    def publish(
        cls,
        hass: Any,
        *,
        domain: str,
        entry_id: str,
        role: str,
        macs: set[str] | list[str] | tuple[str, ...] = (),
        hostnames: dict[str, str] | None = None,
        wan_info: dict[str, Any] | None = None,
    ) -> RouterPeerState:
        """Register or refresh a router peer's MAC ownership and metadata."""
        norm_macs = {m for raw in macs if (m := normalize_mac(raw)) is not None}
        norm_hosts: dict[str, str] = {}
        for raw_mac, raw_host in (hostnames or {}).items():
            nm = normalize_mac(raw_mac)
            cleaned = str(raw_host or "").strip()
            if nm and cleaned:
                norm_hosts[nm] = cleaned
        state = RouterPeerState(
            domain=domain,
            entry_id=entry_id,
            role=role,
            owned_macs=norm_macs,
            hostnames=norm_hosts,
            wan_info=dict(wan_info or {}),
        )
        store = cls._store(hass)
        store[f"{domain}:{entry_id}"] = state
        return state

    @classmethod
    def unregister(cls, hass: Any, domain: str, entry_id: str) -> None:
        """Remove a router peer entry on unload."""
        store = cls._store(hass)
        store.pop(f"{domain}:{entry_id}", None)

    @classmethod
    def is_mac_owned_by_primary(
        cls,
        hass: Any,
        mac: str | None,
        *,
        exclude_domain: str | None = None,
    ) -> bool:
        """Return True when a primary LAN tracker (e.g. OpenWrt) already owns ``mac``."""
        nm = normalize_mac(mac)
        if nm is None:
            return False
        for peer in cls._store(hass).values():
            if exclude_domain and peer.domain == exclude_domain:
                continue
            if peer.role == "primary_lan_tracker" and nm in peer.owned_macs:
                return True
        return False

    @classmethod
    def resolve_hostname(
        cls,
        hass: Any,
        mac: str | None,
        *,
        exclude_domain: str | None = None,
    ) -> str | None:
        """Look up a friendly DHCP hostname contributed by peer routers for ``mac``."""
        nm = normalize_mac(mac)
        if nm is None:
            return None
        for peer in cls._store(hass).values():
            if exclude_domain and peer.domain == exclude_domain:
                continue
            host = peer.hostnames.get(nm)
            if host:
                return host
        return None
