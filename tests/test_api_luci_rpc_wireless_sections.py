"""Tests for wireless discovery and toggles over LuCI RPC."""

import json
import os
import shlex
import subprocess
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.openwrt.api.base import WirelessInterface
from custom_components.openwrt.api.luci_rpc import LuciRpcClient, LuciRpcError

UCI_EXPORT = """
config wifi-device 'radio1'
    option band '5g'
config wifi-iface 'default_radio1'
    option device 'radio1'
    option ssid 'Main'
config wifi-iface 'temp_radio1'
    option device 'radio1'
    option ssid 'Temp'
    option disabled '1'
config wifi-iface 'guest_radio1'
    option device 'radio1'
    option ssid 'Guest'
"""


@pytest.fixture
def luci_client() -> LuciRpcClient:
    """Return a LuCI RPC client on a router with the wireless package."""
    client = LuciRpcClient(
        MagicMock(), MagicMock(), host="192.168.1.1", username="root", password="x"
    )
    client.packages.wireless = True
    return client


def _iface(section: str, ssid: str, ifname: str | None) -> dict[str, Any]:
    """Return an interface of `network.wireless status`."""
    iface: dict[str, Any] = {"section": section, "config": {"ssid": ssid}}
    if ifname:
        iface["ifname"] = ifname
    return iface


def _router(status: dict[str, Any], bsses: dict[str, dict[str, Any]]):
    """Simulate a router's shell replies."""

    async def execute(command: str) -> str:
        if command.startswith("ubus call network.wireless status"):
            return json.dumps(status)
        if command == "uci export wireless":
            return UCI_EXPORT
        if command.startswith("ubus call iwinfo devices"):
            return json.dumps({"devices": list(bsses)})
        if command.startswith("ubus call iwinfo info"):
            device = json.loads(shlex.split(command)[4])["device"]
            return json.dumps(bsses[device])
        return ""

    return execute


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("pending", "listed", "unlisted_before", "added"),
    [
        (True, False, [], []),  # netifd lists no ifname yet
        (True, True, [], []),  # only leftovers of UCI networks
        (False, True, [], ["phy1-ap2", "phy1-ap3"]),  # settled netifd: both are new
        (True, True, ["phy1-ap3"], ["phy1-ap3"]),  # never listed, kept
    ],
)
async def test_leftover_bss_is_not_added_while_netifd_reconfigures(
    luci_client: LuciRpcClient,
    pending: bool,
    listed: bool,
    unlisted_before: list[str],
    added: list[str],
) -> None:
    """Skip new unknown kernel interfaces while a radio's status is pending."""
    # The last poll, before temp_radio1 was switched off.
    luci_client.coordinator = MagicMock()
    luci_client.coordinator.data.wireless_interfaces = [
        WirelessInterface(name="phy1-ap0", section="default_radio1"),
        WirelessInterface(name="phy1-ap1", section="temp_radio1"),
        WirelessInterface(name="phy1-ap2", section="guest_radio1"),
        *(WirelessInterface(name=name) for name in unlisted_before),
    ]
    # temp_radio1 was just disabled: netifd already lists Guest as phy1-ap1,
    # but hostapd still runs it as phy1-ap2. netifd never lists phy1-ap3.
    status = {
        "radio0": {"pending": False, "interfaces": []},
        "radio1": {
            "pending": pending,
            "interfaces": [
                _iface("default_radio1", "Main", "phy1-ap0" if listed else None),
                _iface("guest_radio1", "Guest", "phy1-ap1" if listed else None),
            ],
        },
    }
    bsses = {
        f"phy1-ap{number}": {"ssid": ssid, "bssid": f"02:00:00:00:00:0{number}"}
        for number, ssid in enumerate(("Main", "Temp", "Guest", "Open"))
    }

    router = _router(status, bsses)
    with patch.object(luci_client, "execute_command", side_effect=router):
        interfaces = await luci_client.get_wireless_interfaces()

    assert {w.name for w in interfaces if not w.section} == set(added)
    assert {w.section for w in interfaces if w.section} == {
        "default_radio1",
        "temp_radio1",
        "guest_radio1",
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("reply", "success"),
    [
        ({"return_value": "__HA_RC__0\n"}, True),
        # Refused by sys.exec and file.exec alike.
        ({"side_effect": LuciRpcError("Access denied")}, False),
    ],
)
async def test_refused_wireless_state_change_is_logged(
    luci_client: LuciRpcClient,
    caplog: pytest.LogCaptureFixture,
    reply: dict[str, Any],
    success: bool,
) -> None:
    """A toggle returns False and logs an error when the router refuses it."""
    with patch.object(luci_client, "_rpc_call", new_callable=AsyncMock, **reply):
        assert await luci_client.set_wireless_enabled("radio1", False) is success
        assert (
            await luci_client.set_wireless_network_enabled(
                "default_radio1", "radio1", True, disable_radio=False
            )
            is success
        )

    errors = [r for r in caplog.records if r.levelname == "ERROR"]
    assert len(errors) == (0 if success else 2)


@pytest.mark.asyncio
@pytest.mark.parametrize("sys_exec", [True, False])
async def test_router_shell_error_is_logged(
    luci_client: LuciRpcClient,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    sys_exec: bool,
) -> None:
    """The message of a failing uci reaches the log over both exec paths."""
    uci = tmp_path / "uci"
    uci.write_text('#!/bin/sh\necho "uci: Entry not found: $2" >&2\nexit 1\n')
    uci.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")

    async def rpc_call(endpoint: str, method: str, params: list[Any]) -> Any:
        if endpoint == "sys" and not sys_exec:
            raise LuciRpcError("Access denied")
        command = params[0] if endpoint == "sys" else params[2]["params"][1]
        done = subprocess.run(
            ["/bin/sh", "-c", command], capture_output=True, text=True, check=False
        )
        if endpoint == "sys":
            return done.stdout
        return {"stdout": done.stdout, "stderr": done.stderr}

    with patch.object(luci_client, "_rpc_call", side_effect=rpc_call):
        assert not await luci_client.set_wireless_enabled("wifinet0", False)

    assert "Entry not found: wireless.@wifi-iface[0].disabled=1" in caplog.text
