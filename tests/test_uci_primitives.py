"""Test the UCI primitives of the SSH, ubus and LuCI RPC clients."""

import json
import shlex
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.openwrt.api.base import OpenWrtCommandError
from custom_components.openwrt.api.luci_rpc import LuciRpcClient, LuciRpcError
from custom_components.openwrt.api.ssh import SshClient
from custom_components.openwrt.api.ubus import UbusClient


@pytest.fixture
def ssh_client() -> SshClient:
    return SshClient(MagicMock(), MagicMock(), "192.0.2.1", "root", "pw")


@pytest.fixture
def ubus_client() -> UbusClient:
    return UbusClient(MagicMock(), MagicMock(), "192.0.2.1", "ha", "pw")


@pytest.fixture
def luci_client() -> LuciRpcClient:
    return LuciRpcClient(MagicMock(), MagicMock(), "192.0.2.1", "root", "pw")


def _sh(output: str, code: int = 0) -> str:
    """What SshClient.file_exec reads back: the output and the exit code marker."""
    return f"{output}\n__HA_RC__{code}"


async def test_ssh_uci_runs_ubus_cli_with_the_json_as_one_argument(ssh_client):
    """Values reach `ubus call uci` as data, whatever shell syntax they hold."""
    evil = "x'; reboot; $(reboot)"
    with patch.object(ssh_client, "_exec", new_callable=AsyncMock) as run:
        run.return_value = _sh('{"section": "cfg0e2a1b"}')
        section = await ssh_client.uci_add("dhcp", "host", {"name": evil})

    assert section == "cfg0e2a1b"
    argv = shlex.split(run.call_args[0][0].split(" 2>&1;")[0])
    assert argv[:4] == ["ubus", "call", "uci", "add"]
    assert json.loads(argv[4]) == {
        "config": "dhcp",
        "type": "host",
        "values": {"name": evil},
    }


async def test_ssh_uci_get_all_returns_the_sections(ssh_client):
    sections = {"cfg1": {".type": "host", "ip": "192.0.2.10"}}
    with patch.object(ssh_client, "_exec", new_callable=AsyncMock) as run:
        run.return_value = _sh(json.dumps({"values": sections}))
        assert await ssh_client.uci_get_all("dhcp") == sections


async def test_ssh_uci_changes_reads_the_staged_changes(ssh_client):
    with patch.object(ssh_client, "_exec", new_callable=AsyncMock) as run:
        run.return_value = _sh('{"changes": []}')
        assert await ssh_client.uci_changes("dhcp") == []
        run.return_value = _sh("{}")  # as ubus answers when nothing is staged
        assert await ssh_client.uci_changes("dhcp") == []
        run.return_value = _sh('{"changes": [["remove", "cfg1"]]}')
        assert await ssh_client.uci_changes("dhcp") == [["remove", "cfg1"]]


async def test_ssh_uci_failure_raises_with_the_routers_message(ssh_client):
    with patch.object(ssh_client, "_exec", new_callable=AsyncMock) as run:
        run.return_value = _sh("Command failed: Invalid argument", 255)
        with pytest.raises(OpenWrtCommandError, match="Invalid argument"):
            await ssh_client.uci_commit("dhcp")


async def test_uci_raises_when_the_connection_cannot_run_commands(ssh_client):
    """file_exec answers nothing on a connection that cannot run commands."""
    with patch.object(ssh_client, "_exec", new_callable=AsyncMock, return_value=""):
        with pytest.raises(OpenWrtCommandError, match="cannot be run"):
            await ssh_client.uci_revert("dhcp")


async def test_ssh_service_reload_runs_the_init_script_and_checks_it(ssh_client):
    with patch.object(ssh_client, "_exec", new_callable=AsyncMock) as run:
        run.return_value = _sh("")
        await ssh_client.service_reload("dnsmasq")
        assert run.call_args[0][0].startswith("/etc/init.d/dnsmasq reload")

        run.return_value = _sh("dnsmasq: bad config", 1)
        with pytest.raises(OpenWrtCommandError, match="bad config"):
            await ssh_client.service_reload("dnsmasq")


async def test_ubus_uci_get_all_unwraps_values(ubus_client):
    sections = {"cfg1": {".type": "host"}}
    with patch.object(ubus_client, "_call", new_callable=AsyncMock) as call:
        call.return_value = {"values": sections}
        assert await ubus_client.uci_get_all("dhcp") == sections
    call.assert_awaited_once_with("uci", "get", {"config": "dhcp"})


async def test_ubus_uci_changes_returns_the_staged_changes(ubus_client):
    changes = [["set", "cfg1", "ip", "192.0.2.10"]]
    with patch.object(ubus_client, "_call", new_callable=AsyncMock) as call:
        call.return_value = {"changes": changes}
        assert await ubus_client.uci_changes("dhcp") == changes
    call.assert_awaited_once_with("uci", "changes", {"config": "dhcp"})


async def test_ubus_uci_add_returns_the_new_section_id(ubus_client):
    with patch.object(ubus_client, "_call", new_callable=AsyncMock) as call:
        call.return_value = {"section": "cfg0e2a1b"}
        assert await ubus_client.uci_add("dhcp", "host", {"ip": "192.0.2.10"}) == (
            "cfg0e2a1b"
        )
    call.assert_awaited_once_with(
        "uci", "add", {"config": "dhcp", "type": "host", "values": {"ip": "192.0.2.10"}}
    )


@pytest.mark.parametrize(
    ("method", "args", "params"),
    [
        (
            "uci_set",
            ("dhcp", "cfg1", {"ip": "192.0.2.11"}),
            {"config": "dhcp", "section": "cfg1", "values": {"ip": "192.0.2.11"}},
        ),
        ("uci_delete", ("dhcp", "cfg1"), {"config": "dhcp", "section": "cfg1"}),
        ("uci_commit", ("dhcp",), {"config": "dhcp"}),
        ("uci_revert", ("dhcp",), {"config": "dhcp"}),
    ],
)
async def test_ubus_uci_writes_call_the_uci_object(ubus_client, method, args, params):
    with patch.object(ubus_client, "_call", new_callable=AsyncMock) as call:
        await getattr(ubus_client, method)(*args)
    call.assert_awaited_once_with("uci", method.removeprefix("uci_"), params)


async def test_ubus_service_reload_uses_rc_init_and_refreshes_the_slow_poll(
    ubus_client,
):
    ubus_client._last_slow_poll_time = 123.0
    with patch.object(ubus_client, "_call", new_callable=AsyncMock) as call:
        await ubus_client.service_reload("dnsmasq")
    call.assert_awaited_once_with("rc", "init", {"name": "dnsmasq", "action": "reload"})
    assert ubus_client._last_slow_poll_time == 0.0


async def test_luci_uci_get_all_returns_the_sections(luci_client):
    sections = {"cfg1": {".type": "host"}}
    with patch.object(luci_client, "_rpc_call", new_callable=AsyncMock) as rpc:
        rpc.return_value = sections
        assert await luci_client.uci_get_all("dhcp") == sections
    rpc.assert_awaited_once_with("uci", "get_all", ["dhcp"])


async def test_luci_uci_add_sets_each_option_on_the_new_section(luci_client):
    with patch.object(luci_client, "_rpc_call", new_callable=AsyncMock) as rpc:
        rpc.side_effect = ["cfg0e2a1b", True, True]
        section = await luci_client.uci_add(
            "dhcp", "host", {"mac": "aa:bb:cc:dd:ee:ff", "ip": "192.0.2.10"}
        )
    assert section == "cfg0e2a1b"
    assert [c.args for c in rpc.await_args_list] == [
        ("uci", "add", ["dhcp", "host"]),
        ("uci", "set", ["dhcp", "cfg0e2a1b", "mac", "aa:bb:cc:dd:ee:ff"]),
        ("uci", "set", ["dhcp", "cfg0e2a1b", "ip", "192.0.2.10"]),
    ]


@pytest.mark.parametrize(
    ("answer", "changes"),
    [
        ([], []),
        ({}, []),
        ({"dhcp": [["remove", "cfg1"]]}, [["remove", "cfg1"]]),
        ([["remove", "cfg1"]], [["remove", "cfg1"]]),
    ],
)
async def test_luci_uci_changes_accepts_a_list_or_a_dict_by_config(
    luci_client, answer, changes
):
    with patch.object(luci_client, "_rpc_call", new_callable=AsyncMock) as rpc:
        rpc.return_value = answer
        assert await luci_client.uci_changes("dhcp") == changes
    rpc.assert_awaited_once_with("uci", "changes", ["dhcp"])


async def test_luci_uci_changes_failure_raises(luci_client):
    with patch.object(luci_client, "_rpc_call", new_callable=AsyncMock) as rpc:
        rpc.return_value = None
        with pytest.raises(LuciRpcError, match="uci changes failed"):
            await luci_client.uci_changes("dhcp")


@pytest.mark.parametrize(
    ("method", "args", "rpc_args"),
    [
        ("uci_delete", ("dhcp", "cfg1"), ("uci", "delete", ["dhcp", "cfg1"])),
        ("uci_commit", ("dhcp",), ("uci", "commit", ["dhcp"])),
        ("uci_revert", ("dhcp",), ("uci", "revert", ["dhcp"])),
    ],
)
async def test_luci_uci_writes_call_the_uci_endpoint(
    luci_client, method, args, rpc_args
):
    with patch.object(luci_client, "_rpc_call", new_callable=AsyncMock) as rpc:
        rpc.return_value = True
        await getattr(luci_client, method)(*args)
    rpc.assert_awaited_once_with(*rpc_args)


async def test_luci_uci_failure_raises(luci_client):
    """The endpoint answers false, or nothing, when a uci call fails."""
    with patch.object(luci_client, "_rpc_call", new_callable=AsyncMock) as rpc:
        rpc.return_value = None
        with pytest.raises(LuciRpcError, match="uci commit failed"):
            await luci_client.uci_commit("dhcp")
