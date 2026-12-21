"""Tests for Tailscale sensor and binary sensor entities."""

from __future__ import annotations

import pytest

from custom_components.openwrt.api.base import (
    OpenWrtPackages,
    OpenWrtPermissions,
    TailscalePeer,
    TailscaleStatus,
)
from custom_components.openwrt.const import CONF_ENABLE_VPN
from tests.tailscale_test_helpers import (
    ENTRY_ID,
    KEY_EXPIRY,
    make_coordinator,
    make_data,
    make_entry,
    make_status,
    setup_binary_sensors,
    setup_sensors,
)


def test_sensors_created_with_tsvpn_unique_ids() -> None:
    """All sensors use the _tsvpn_ token; traffic counters are disabled."""
    sensors = setup_sensors(make_data(), make_entry())

    assert set(sensors) == {
        "tsvpn_backend_state",
        "tsvpn_ip",
        "tsvpn_home_derp",
        "tsvpn_peers_online",
        "tsvpn_key_expiry",
        "tsvpn_rx",
        "tsvpn_tx",
    }
    for entity in sensors.values():
        assert entity.unique_id.startswith(f"{ENTRY_ID}_tsvpn_")
    assert sensors["tsvpn_rx"].entity_registry_enabled_default is False
    assert sensors["tsvpn_tx"].entity_registry_enabled_default is False
    assert sensors["tsvpn_home_derp"].entity_registry_enabled_default is False
    assert sensors["tsvpn_backend_state"].entity_registry_enabled_default is True


def test_sensor_values_and_attributes() -> None:
    """Sensor values come from the parsed status."""
    sensors = setup_sensors(make_data(), make_entry())

    state = sensors["tsvpn_backend_state"]
    assert state.native_value == "running"
    assert "running" in state.entity_description.options
    assert state.extra_state_attributes == {
        "version": "1.98.3-1 (OpenWrt)",
        "needs_login": False,
        "exit_node_in_use": False,
    }
    ip = sensors["tsvpn_ip"]
    assert ip.native_value == "100.64.0.1"
    assert ip.extra_state_attributes["ipv6"] == "fd7a:115c:a1e0::1"
    assert ip.extra_state_attributes["advertised_routes"] == ["198.51.100.0/24"]
    assert sensors["tsvpn_peers_online"].native_value == 1
    assert sensors["tsvpn_peers_online"].extra_state_attributes == {
        "total": 2,
        "offline": 1,
    }
    assert sensors["tsvpn_key_expiry"].native_value == KEY_EXPIRY
    assert sensors["tsvpn_home_derp"].native_value == "waw"
    assert sensors["tsvpn_rx"].native_value == 2.0
    assert sensors["tsvpn_tx"].native_value == 1.0


def test_optional_sensors_skipped() -> None:
    """No key-expiry sensor without expiry, no counters without tailscale0."""
    status = make_status(rx_bytes=None, tx_bytes=None)
    status.self_node.key_expiry = None
    sensors = setup_sensors(make_data(status), make_entry())

    assert "tsvpn_key_expiry" not in sensors
    assert "tsvpn_rx" not in sensors
    assert "tsvpn_tx" not in sensors


@pytest.mark.parametrize(
    ("options", "permissions", "packages"),
    [
        ({}, OpenWrtPermissions(read_vpn=True), OpenWrtPackages(tailscale=True)),
        (
            {CONF_ENABLE_VPN: False},
            OpenWrtPermissions(read_vpn=True),
            OpenWrtPackages(tailscale=True),
        ),
        (
            {CONF_ENABLE_VPN: True},
            OpenWrtPermissions(read_vpn=False),
            OpenWrtPackages(tailscale=True),
        ),
        (
            {CONF_ENABLE_VPN: True},
            OpenWrtPermissions(read_vpn=True),
            OpenWrtPackages(tailscale=False),
        ),
    ],
)
def test_entities_gated(options, permissions, packages) -> None:
    """Nothing is created unless VPN is enabled, permitted and installed."""
    data = make_data(permissions=permissions, packages=packages)
    entry = make_entry(options)

    assert setup_sensors(data, entry) == {}
    assert setup_binary_sensors(data, entry) == {}


def test_entities_wait_for_first_status() -> None:
    """No entities before the first successful fetch."""
    data = make_data()
    data.tailscale = None

    assert setup_sensors(data, make_entry()) == {}
    assert setup_binary_sensors(data, make_entry()) == {}


def test_binary_sensors_and_peers() -> None:
    """Connected/problem sensors plus disabled-by-default peer sensors."""
    data = make_data()
    binary = setup_binary_sensors(data, make_entry())

    assert set(binary) == {
        "tsvpn_connected",
        "tsvpn_health",
        "tsvpn_peer_nPeerA_online",
        "tsvpn_peer_nPeerB_online",
    }
    assert binary["tsvpn_connected"].is_on is True
    assert binary["tsvpn_health"].is_on is False
    assert binary["tsvpn_health"].extra_state_attributes == {
        "messages": [],
        "needs_login": False,
    }

    peer_a = binary["tsvpn_peer_nPeerA_online"]
    assert peer_a.unique_id == f"{ENTRY_ID}_tsvpn_peer_nPeerA_online"
    # Real HA reads this from the description (the test Entity mock does not).
    assert peer_a.entity_description.entity_registry_enabled_default is False
    assert peer_a.entity_description.translation_placeholders == {"peer": "peer-a"}
    assert peer_a.is_on is True
    assert peer_a.extra_state_attributes["connection"] == "direct"
    assert peer_a.extra_state_attributes["os"] == "windows"
    peer_b = binary["tsvpn_peer_nPeerB_online"]
    assert peer_b.is_on is False
    assert peer_b.extra_state_attributes["last_seen"] == "2026-09-30T16:54:24+00:00"


def test_problem_sensor_on_health_or_login() -> None:
    """Health warnings or a required login turn the problem sensor on."""
    binary = setup_binary_sensors(
        make_data(make_status(health=["warning"])), make_entry()
    )
    assert binary["tsvpn_health"].is_on is True
    assert binary["tsvpn_health"].extra_state_attributes["messages"] == ["warning"]

    binary = setup_binary_sensors(
        make_data(make_status(needs_login=True, backend_state="needs_login")),
        make_entry(),
    )
    assert binary["tsvpn_health"].is_on is True
    assert binary["tsvpn_connected"].is_on is False


def test_daemon_unavailable_state() -> None:
    """A stopped daemon is a state, not an unavailable entity."""
    data = make_data()
    sensors = setup_sensors(data, make_entry())
    binary = setup_binary_sensors(data, make_entry())

    data.tailscale = TailscaleStatus(
        daemon_running=False, backend_state="daemon_unavailable"
    )

    assert sensors["tsvpn_backend_state"].available is True
    assert sensors["tsvpn_backend_state"].native_value == "daemon_unavailable"
    assert binary["tsvpn_connected"].is_on is False
    # Peers are unknown while the daemon is down.
    assert binary["tsvpn_peer_nPeerA_online"].available is False


def test_removed_peer_becomes_unavailable() -> None:
    """A peer missing from new data is unavailable, not deleted."""
    data = make_data()
    binary = setup_binary_sensors(data, make_entry())
    peer_b = binary["tsvpn_peer_nPeerB_online"]
    assert peer_b.available is True

    data.tailscale = make_status(peers=[data.tailscale.peers[0]])

    assert peer_b.available is False
    assert peer_b.is_on is False
    assert peer_b.extra_state_attributes == {}


def test_new_peer_added_later() -> None:
    """Discovery adds peers that appear after setup, without duplicates."""
    from custom_components.openwrt.binary_sensor import (
        _async_setup_tailscale_binary_sensors,
    )

    data = make_data()
    coordinator = make_coordinator(data)
    entry = make_entry()
    tracked: set[str] = set()
    first: list = []
    _async_setup_tailscale_binary_sensors(coordinator, entry, first, tracked)

    data.tailscale.peers.append(TailscalePeer(node_id="nPeerC", hostname="peer-c"))
    second: list = []
    _async_setup_tailscale_binary_sensors(coordinator, entry, second, tracked)

    assert len(first) == 4
    assert [e.entity_description.key for e in second] == ["tsvpn_peer_nPeerC_online"]
