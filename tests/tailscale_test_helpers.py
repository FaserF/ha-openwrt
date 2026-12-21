"""Shared builders for Tailscale entity tests."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock

from custom_components.openwrt.api.base import (
    OpenWrtData,
    OpenWrtPackages,
    OpenWrtPermissions,
    TailscalePeer,
    TailscaleStatus,
)
from custom_components.openwrt.const import CONF_ENABLE_VPN

ENTRY_ID = "test_entry"
KEY_EXPIRY = datetime(2027, 2, 19, 15, 49, 27, tzinfo=UTC)


def make_status(**overrides) -> TailscaleStatus:
    """Return an anonymized running status with two peers."""
    status = TailscaleStatus(
        daemon_running=True,
        backend_state="running",
        version="1.98.3-1 (OpenWrt)",
        self_node=TailscalePeer(
            node_id="nSelf",
            hostname="router",
            dns_name="router.example.ts.net",
            ip_addresses=["100.64.0.1", "fd7a:115c:a1e0::1"],
            online=True,
            relay="waw",
            key_expiry=KEY_EXPIRY,
        ),
        advertised_routes=["198.51.100.0/24"],
        magic_dns_suffix="example.ts.net",
        peers=[
            TailscalePeer(
                node_id="nPeerA",
                hostname="peer-a",
                os="windows",
                ip_addresses=["100.64.0.2"],
                online=True,
                connection="direct",
            ),
            TailscalePeer(
                node_id="nPeerB",
                hostname="peer-b",
                os="linux",
                ip_addresses=["100.64.0.3"],
                online=False,
                last_seen=datetime(2026, 9, 30, 16, 54, 24, tzinfo=UTC),
            ),
        ],
        rx_bytes=2 * 1024 * 1024,
        tx_bytes=1024 * 1024,
    )
    for key, value in overrides.items():
        setattr(status, key, value)
    return status


def make_data(status: TailscaleStatus | None = None, **kwargs) -> OpenWrtData:
    return OpenWrtData(
        permissions=kwargs.get("permissions", OpenWrtPermissions(read_vpn=True)),
        packages=kwargs.get("packages", OpenWrtPackages(tailscale=True)),
        tailscale=status if status is not None else make_status(),
    )


def make_entry(options: dict | None = None) -> MagicMock:
    entry = MagicMock()
    entry.entry_id = ENTRY_ID
    entry.unique_id = "router-unique-id"
    entry.data = {"host": "192.0.2.1"}
    entry.options = {CONF_ENABLE_VPN: True} if options is None else options
    return entry


def make_coordinator(data: OpenWrtData) -> MagicMock:
    coordinator = MagicMock()
    coordinator.data = data
    coordinator.last_update_success = True
    return coordinator


def setup_sensors(data: OpenWrtData, entry: MagicMock) -> dict:
    from custom_components.openwrt.sensors.tailscale import (
        _async_setup_tailscale_sensors,
    )

    entities: list = []
    _async_setup_tailscale_sensors(make_coordinator(data), entry, entities, set())
    return {e.entity_description.key: e for e in entities}


def setup_binary_sensors(data: OpenWrtData, entry: MagicMock) -> dict:
    from custom_components.openwrt.binary_sensor import (
        _async_setup_tailscale_binary_sensors,
    )

    entities: list = []
    _async_setup_tailscale_binary_sensors(
        make_coordinator(data), entry, entities, set()
    )
    return {e.entity_description.key: e for e in entities}
