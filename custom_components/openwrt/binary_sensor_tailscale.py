"""Tailscale binary sensor setup helpers for OpenWrt."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.config_entries import ConfigEntry

from .api.base import OpenWrtData
from .coordinator import OpenWrtDataCoordinator
from .sensors.tailscale import find_tailscale_peer, tailscale_entities_enabled

if TYPE_CHECKING:
    from .binary_sensor import OpenWrtBinarySensorEntity


def _tailscale_peer_attrs(data: OpenWrtData, node_id: str) -> dict[str, Any]:
    peer = find_tailscale_peer(data, node_id)
    if peer is None:
        return {}
    return {
        "hostname": peer.hostname,
        "os": peer.os,
        "ip_addresses": peer.ip_addresses,
        "connection": peer.connection,
        "relay": peer.relay,
        "last_seen": peer.last_seen.isoformat() if peer.last_seen else None,
        "exit_node": peer.exit_node,
    }


def _async_setup_tailscale_binary_sensors(
    coordinator: OpenWrtDataCoordinator,
    entry: ConfigEntry,
    entities: list[OpenWrtBinarySensorEntity],
    tracked_keys: set[str],
) -> None:
    """Set up Tailscale VPN binary sensors (router status and peers)."""
    from .binary_sensor import OpenWrtBinarySensorDescription, OpenWrtBinarySensorEntity

    data = coordinator.data
    if not tailscale_entities_enabled(data, entry) or data.tailscale is None:
        return

    def ts_available(d: OpenWrtData) -> bool:
        return d.tailscale is not None

    descriptions = [
        OpenWrtBinarySensorDescription(
            key="tsvpn_connected",
            name="Tailscale VPN Connected",
            translation_key="tsvpn_connected",
            device_class=BinarySensorDeviceClass.CONNECTIVITY,
            is_on_fn=lambda d: bool(
                d.tailscale
                and d.tailscale.backend_state == "running"
                and d.tailscale.self_node.online
            ),
            available_fn=ts_available,
        ),
        OpenWrtBinarySensorDescription(
            key="tsvpn_health",
            name="Tailscale VPN Problem",
            translation_key="tsvpn_health",
            device_class=BinarySensorDeviceClass.PROBLEM,
            is_on_fn=lambda d: bool(
                d.tailscale and (d.tailscale.health or d.tailscale.needs_login)
            ),
            attrs_fn=lambda d: {
                "messages": d.tailscale.health if d.tailscale else [],
                "needs_login": bool(d.tailscale and d.tailscale.needs_login),
            },
            available_fn=ts_available,
        ),
    ]

    # Peers are keyed by StableNodeID (hostnames change, node keys rotate) and
    # disabled by default to keep large tailnets out of the registry.
    for peer in data.tailscale.peers:
        descriptions.append(
            OpenWrtBinarySensorDescription(
                key=f"tsvpn_peer_{peer.node_id}_online",
                name=f"Tailscale Peer {peer.hostname or peer.node_id}",
                translation_key="tsvpn_peer_online",
                translation_placeholders={"peer": peer.hostname or peer.node_id},
                device_class=BinarySensorDeviceClass.CONNECTIVITY,
                entity_registry_enabled_default=False,
                is_on_fn=lambda d, n=peer.node_id: bool(
                    (p := find_tailscale_peer(d, n)) and p.online
                ),
                attrs_fn=lambda d, n=peer.node_id: _tailscale_peer_attrs(d, n),
                available_fn=lambda d, n=peer.node_id: (
                    find_tailscale_peer(d, n) is not None
                ),
            )
        )

    for description in descriptions:
        if description.key not in tracked_keys:
            tracked_keys.add(description.key)
            entities.append(OpenWrtBinarySensorEntity(coordinator, entry, description))
