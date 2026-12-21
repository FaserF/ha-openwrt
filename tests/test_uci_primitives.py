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
        "uci",
        "add",
        {"config": "dhcp", "type": "host", "values": {"ip": "192.0.2.10"}},
        retry=False,
    )


@pytest.mark.parametrize(
    ("method", "args", "params", "extra"),
    [
        (
            "uci_set",
            ("dhcp", "cfg1", {"ip": "192.0.2.11"}),
            {"config": "dhcp", "section": "cfg1", "values": {"ip": "192.0.2.11"}},
            {},
        ),
        ("uci_delete", ("dhcp", "cfg1"), {"config": "dhcp", "section": "cfg1"}, {}),
        ("uci_commit", ("dhcp",), {"config": "dhcp"}, {"retry": False}),
        ("uci_revert", ("dhcp",), {"config": "dhcp"}, {}),
    ],
)
async def test_ubus_uci_writes_call_the_uci_object(
    ubus_client, method, args, params, extra
):
    with patch.object(ubus_client, "_call", new_callable=AsyncMock) as call:
        await getattr(ubus_client, method)(*args)
    call.assert_awaited_once_with("uci", method.removeprefix("uci_"), params, **extra)


async def test_ubus_service_reload_uses_file_exec_and_refreshes_the_slow_poll(
    ubus_client,
):
    ubus_client._last_slow_poll_time = 123.0
    with patch.object(
        ubus_client, "file_exec", new_callable=AsyncMock, return_value={"code": 0}
    ) as run:
        await ubus_client.service_reload("dnsmasq")
    run.assert_awaited_once_with("/etc/init.d/dnsmasq", ["reload"])
    assert ubus_client._last_slow_poll_time == 0.0

    with patch.object(
        ubus_client,
        "file_exec",
        new_callable=AsyncMock,
        return_value={"code": 1, "stderr": "bad config"},
    ):
        with pytest.raises(OpenWrtCommandError, match="bad config"):
            await ubus_client.service_reload("dnsmasq")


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
    assert [(c.args, c.kwargs) for c in rpc.await_args_list] == [
        (("uci", "add", ["dhcp", "host"]), {"retry": False}),
        (("uci", "set", ["dhcp", "cfg0e2a1b", "mac", "aa:bb:cc:dd:ee:ff"]), {}),
        (("uci", "set", ["dhcp", "cfg0e2a1b", "ip", "192.0.2.10"]), {}),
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


def test_parse_odhcpd_leases_normalizes_mac_address_and_valid():
    from custom_components.openwrt.api.models.network import parse_odhcpd_leases

    raw = {
        "device": {
            "br-lan": {
                "leases": [
                    {
                        "mac": "AABBCCDDEEFF",
                        "hostname": "laptop",
                        "address": "192.0.2.42",
                        "valid": 3600,
                    }
                ]
            }
        }
    }
    parsed = parse_odhcpd_leases(raw, "v4")
    assert len(parsed) == 1
    assert parsed[0].mac == "aa:bb:cc:dd:ee:ff"
    assert parsed[0].ip == "192.0.2.42"
    assert parsed[0].expires == 3600
    assert parsed[0].hostname == "laptop"
    assert parsed[0].type == "v4"


async def test_services_dhcp_apply_waits_for_revert_on_repeated_cancellation():
    import asyncio

    from custom_components.openwrt import services_dhcp

    started = asyncio.Event()
    release = asyncio.Event()
    finished = asyncio.Event()

    async def slow_revert(_client):
        started.set()
        await release.wait()
        finished.set()

    async def failing_change():
        raise RuntimeError("boom")

    client = MagicMock()
    with patch.object(services_dhcp, "_revert", side_effect=slow_revert):
        task = asyncio.create_task(
            services_dhcp._apply(client, failing_change, ("dnsmasq",))
        )
        await started.wait()
        task.cancel()
        await asyncio.sleep(0)
        assert not task.done()
        assert not finished.is_set()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert finished.is_set()


async def test_ssh_uci_add_does_not_retry(ssh_client):
    with patch.object(ssh_client, "_exec", new_callable=AsyncMock) as run:
        run.return_value = _sh('{"section": "cfg0e2a1b"}')
        await ssh_client.uci_add("dhcp", "host", {"ip": "192.0.2.10"})
    assert run.call_args.kwargs["retry"] is False
