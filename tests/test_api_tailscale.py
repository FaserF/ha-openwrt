"""Tests for Tailscale status parsing, polling and package detection."""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.openwrt.api.luci_rpc import LuciRpcClient
from custom_components.openwrt.api.ssh import SshClient
from custom_components.openwrt.api.tailscale import (
    RC_MARKER,
    STATE_OPTIONS,
    TAILSCALE_STATUS_COMMAND,
    normalize_backend_state,
    parse_tailscale_output,
)
from custom_components.openwrt.api.ubus import UbusClient

HOST = "192.0.2.1"
AUTH_URL = "https://login.example.invalid/a/0123456789abcdef"
LOGIN_NAME = "someone@example.invalid"


def make_status(**overrides: Any) -> dict[str, Any]:
    """Return an anonymized `tailscale status --json` document."""
    doc: dict[str, Any] = {
        "Version": "1.98.3-1 (OpenWrt)",
        "TUN": True,
        "BackendState": "Running",
        "HaveNodeKey": True,
        "AuthURL": "",
        "TailscaleIPs": ["100.64.0.1", "fd7a:115c:a1e0::1"],
        "Self": {
            "ID": "nSelf0001CNTRL",
            "PublicKey": "nodekey:00000000000000000000000000000000",
            "HostName": "router",
            "DNSName": "router.example.ts.net.",
            "OS": "linux",
            "TailscaleIPs": ["100.64.0.1", "fd7a:115c:a1e0::1"],
            "PrimaryRoutes": ["198.51.100.0/24"],
            "Addrs": ["203.0.113.10:41641"],
            "CurAddr": "",
            "Relay": "waw",
            "RxBytes": 0,
            "TxBytes": 0,
            "Online": True,
            "Active": False,
            "LastSeen": "0001-01-01T00:00:00Z",
            "KeyExpiry": "2027-02-19T15:49:27.123456789Z",
        },
        "Health": [],
        "MagicDNSSuffix": "example.ts.net",
        "CurrentTailnet": {
            "Name": LOGIN_NAME,
            "MagicDNSSuffix": "example.ts.net",
            "MagicDNSEnabled": True,
        },
        "Peer": {
            "nodekey:aaaa": {
                "ID": "nPeerA0001CNTRL",
                "HostName": "peer-a",
                "DNSName": "peer-a.example.ts.net.",
                "OS": "windows",
                "TailscaleIPs": ["100.64.0.2"],
                "CurAddr": "203.0.113.20:41641",
                "Relay": "fra",
                "RxBytes": 1234,
                "TxBytes": 5678,
                "Online": True,
                "Active": True,
                "LastSeen": "0001-01-01T00:00:00Z",
            },
            "nodekey:bbbb": {
                "ID": "nPeerB0001CNTRL",
                "HostName": "peer-b",
                "OS": "linux",
                "TailscaleIPs": ["100.64.0.3"],
                "CurAddr": "",
                "Relay": "fra",
                "Online": True,
                "Active": True,
                "ExitNodeOption": True,
                "LastSeen": "0001-01-01T00:00:00Z",
            },
            "nodekey:cccc": {
                "ID": "nPeerC0001CNTRL",
                "HostName": "peer-c",
                "OS": "android",
                "TailscaleIPs": ["100.64.0.4"],
                "CurAddr": "",
                "Online": False,
                "Active": False,
                "LastSeen": "2026-09-30T16:54:24.1Z",
                "KeyExpiry": "2027-03-18T10:45:43Z",
            },
        },
        "User": {"1": {"LoginName": LOGIN_NAME, "ProfilePicURL": "https://x"}},
    }
    doc.update(overrides)
    return doc


def wrap(body: str, rc: int = 0, counters: str = "12345\n678\n") -> str:
    """Wrap output the way TAILSCALE_STATUS_COMMAND produces it."""
    return f"{body}\n{RC_MARKER}{rc}\n{counters}"


def test_command_contract() -> None:
    """The command echoes the exit code and reads tailscale0 counters."""
    assert "tailscale status --json" in TAILSCALE_STATUS_COMMAND
    assert f"{RC_MARKER}$?" in TAILSCALE_STATUS_COMMAND
    assert "/sys/class/net/tailscale0/statistics/rx_bytes" in TAILSCALE_STATUS_COMMAND
    # LuCI-RPC wraps the command in single quotes.
    assert "'" not in TAILSCALE_STATUS_COMMAND


def test_parse_running_status() -> None:
    """A running daemon with peers is parsed into the dataclasses."""
    status = parse_tailscale_output(wrap(json.dumps(make_status())))

    assert status is not None
    assert status.daemon_running is True
    assert status.backend_state == "running"
    assert status.version == "1.98.3-1 (OpenWrt)"
    assert status.needs_login is False
    assert status.self_node.node_id == "nSelf0001CNTRL"
    assert status.self_node.ip_addresses == ["100.64.0.1", "fd7a:115c:a1e0::1"]
    assert status.self_node.dns_name == "router.example.ts.net"
    assert status.self_node.relay == "waw"
    assert status.self_node.last_seen is None
    assert status.self_node.key_expiry is not None
    assert status.self_node.key_expiry.tzinfo is not None
    assert status.self_node.key_expiry.year == 2027
    assert status.advertised_routes == ["198.51.100.0/24"]
    assert status.magic_dns_suffix == "example.ts.net"
    assert status.exit_node_in_use is False
    assert status.rx_bytes == 12345
    assert status.tx_bytes == 678

    peers = {p.hostname: p for p in status.peers}
    assert [p.hostname for p in status.peers] == ["peer-a", "peer-b", "peer-c"]
    assert peers["peer-a"].connection == "direct"
    assert peers["peer-b"].connection == "relay"
    assert peers["peer-b"].exit_node_option is True
    assert peers["peer-c"].connection == "idle"
    assert peers["peer-c"].online is False
    assert peers["peer-c"].last_seen is not None
    assert peers["peer-a"].last_seen is None


def test_parse_offline_peer_with_stale_relay_session() -> None:
    """A just-disconnected peer still marked Active is reported as idle."""
    doc = make_status()
    doc["Peer"]["nodekey:bbbb"].update(
        Online=False, Active=True, CurAddr="", LastSeen="2026-10-09T18:40:00.1Z"
    )
    status = parse_tailscale_output(wrap(json.dumps(doc)))

    assert status is not None
    peer = next(p for p in status.peers if p.hostname == "peer-b")
    assert peer.online is False
    assert peer.active is True
    assert peer.connection == "idle"
    assert peer.last_seen is not None


def test_parse_reconnected_peer_has_no_last_seen() -> None:
    """An online peer keeps a stale LastSeen from its last disconnect; hide it."""
    doc = make_status()
    doc["Peer"]["nodekey:aaaa"]["LastSeen"] = "2026-10-09T18:40:00.1Z"
    status = parse_tailscale_output(wrap(json.dumps(doc)))

    assert status is not None
    peer = next(p for p in status.peers if p.hostname == "peer-a")
    assert peer.online is True
    assert peer.last_seen is None


def test_parse_drops_personal_data() -> None:
    """User, tailnet name, auth URL, keys and public endpoints are not kept."""
    doc = make_status(BackendState="NeedsLogin", AuthURL=AUTH_URL)
    status = parse_tailscale_output(wrap(json.dumps(doc)))

    assert status is not None
    assert status.backend_state == "needs_login"
    assert status.needs_login is True
    text = repr(status)
    for secret in (AUTH_URL, LOGIN_NAME, "nodekey:", "203.0.113."):
        assert secret not in text


def test_parse_null_fields() -> None:
    """Null Peer/TailscaleIPs/Health/Self do not raise."""
    doc = make_status(Peer=None, TailscaleIPs=None, Health=None, Self=None)
    status = parse_tailscale_output(wrap(json.dumps(doc)))

    assert status is not None
    assert status.peers == []
    assert status.health == []
    assert status.self_node.ip_addresses == []
    assert status.advertised_routes == []


def test_parse_missing_key_expiry_and_counters() -> None:
    """Disabled key expiry and missing tailscale0 counters map to None."""
    doc = make_status()
    del doc["Self"]["KeyExpiry"]
    status = parse_tailscale_output(wrap(json.dumps(doc), counters=""))

    assert status is not None
    assert status.self_node.key_expiry is None
    assert status.rx_bytes is None
    assert status.tx_bytes is None


def test_parse_tolerates_leading_warning() -> None:
    """A stderr warning printed before the JSON does not break parsing."""
    body = "Warning: client version != tailscaled server version\n" + json.dumps(
        make_status()
    )
    status = parse_tailscale_output(wrap(body))

    assert status is not None
    assert status.backend_state == "running"


def test_parse_health_and_exit_node() -> None:
    """Health messages and an active exit node are reported."""
    doc = make_status(
        Health=["some health warning"], ExitNodeStatus={"ID": "nPeerB0001CNTRL"}
    )
    status = parse_tailscale_output(wrap(json.dumps(doc)))

    assert status is not None
    assert status.health == ["some health warning"]
    assert status.exit_node_in_use is True


def test_parse_daemon_unavailable() -> None:
    """The daemon-down error is reported explicitly, not as unknown."""
    body = (
        "failed to connect to local tailscaled; it doesn't appear to be running "
        "(sudo systemctl start tailscaled ?)"
    )
    status = parse_tailscale_output(wrap(body, rc=1, counters=""))

    assert status is not None
    assert status.daemon_running is False
    assert status.backend_state == "daemon_unavailable"
    assert status.peers == []


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        json.dumps(make_status()),  # no exit-code marker
        wrap("sh: tailscale: not found", rc=127, counters=""),
        wrap('{"BackendState": "Runn', counters=""),  # truncated output
        wrap("no json here", counters=""),
        wrap("[1, 2, 3]", counters=""),
        f"{RC_MARKER}garbage",
    ],
)
def test_parse_unknown_results(raw: str | None) -> None:
    """Transport failures and malformed output return None (keep old data)."""
    assert parse_tailscale_output(raw) is None


def test_normalize_backend_state() -> None:
    """Known states are normalized, everything else is unknown."""
    assert normalize_backend_state("Running") == "running"
    assert normalize_backend_state("NeedsMachineAuth") == "needs_machine_auth"
    assert normalize_backend_state("SomethingNew") == "unknown"
    assert normalize_backend_state("") == "unknown"
    assert set(STATE_OPTIONS) >= {"running", "daemon_unavailable", "unknown"}


@pytest.mark.parametrize("client_class", [UbusClient, SshClient, LuciRpcClient])
async def test_get_tailscale_status_all_transports(client_class) -> None:
    """Every transport runs the same command through execute_command."""
    client = client_class(MagicMock(), MagicMock(), HOST, "user", "pass")
    raw = wrap(json.dumps(make_status()))
    with patch.object(
        client, "execute_command", new_callable=AsyncMock, return_value=raw
    ) as mock_exec:
        status = await client.get_tailscale_status()

    mock_exec.assert_awaited_once_with(TAILSCALE_STATUS_COMMAND)
    assert status is not None
    assert status.backend_state == "running"
