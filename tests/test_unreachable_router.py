"""A router that cannot be reached gets a quick answer, not a round of retries."""

import asyncio
import contextlib
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import pytest

from custom_components.openwrt.api.base import (
    CONNECT_TIMEOUT,
    LOGIN_TIMEOUT,
    DiagnosticResult,
)
from custom_components.openwrt.api.luci_rpc import LuciRpcClient
from custom_components.openwrt.api.ssh import SshClient
from custom_components.openwrt.api.ubus import (
    UbusClient,
    UbusConnectionError,
    UbusTimeoutError,
)
from custom_components.openwrt.config_flow import OpenWrtConfigFlow

HOST = "192.0.2.1"


@pytest.mark.parametrize("client_class", [UbusClient, LuciRpcClient, SshClient])
async def test_diagnostics_without_login_do_not_contact_the_router(
    client_class,
) -> None:
    """Without a login, diagnostics report the login error and stop there."""
    client = client_class(
        MagicMock(), MagicMock(), host=HOST, username="root", password="p"
    )
    client._last_connect_error = ConnectionRefusedError("Connection refused")
    client.execute_command = AsyncMock()
    client._exec = AsyncMock()

    passed: list = []
    results = await client.perform_diagnostics(passed)

    # Checks land in the caller's list, which is what survives a timeout.
    assert results is passed
    # LuCI also reports the missing session, which the repair step relies on.
    assert [r.name for r in results][1:] in ([], ["LuCI Session"])
    assert "refused" in results[0].message
    client.session.post.assert_not_called()
    client.session.get.assert_not_called()
    client.execute_command.assert_not_awaited()
    client._exec.assert_not_awaited()


@pytest.mark.parametrize("client_class", [UbusClient, LuciRpcClient, SshClient])
async def test_diagnostics_after_login_check_the_router(client_class) -> None:
    """With a working login, the diagnostics go on to query the router."""
    client = client_class(
        MagicMock(), MagicMock(), host=HOST, username="root", password="p"
    )
    client._connected = True
    client.execute_command = AsyncMock(side_effect=OSError("no answer"))
    client._exec = AsyncMock(side_effect=OSError("no answer"))

    with contextlib.suppress(Exception):
        await client.perform_diagnostics()

    assert (
        client.session.post.called
        or client.execute_command.await_count
        or client._exec.await_count
    )


@pytest.mark.parametrize("client_class", [UbusClient, LuciRpcClient])
async def test_http_login_has_a_connect_limit(client_class) -> None:
    """The login stops waiting for an unreachable router after CONNECT_TIMEOUT."""
    client = client_class(
        MagicMock(), MagicMock(), host=HOST, username="u", password="p"
    )
    client.session.post = MagicMock(side_effect=TimeoutError)

    with pytest.raises(Exception):  # noqa: B017, PT011
        await client.connect()

    assert client.session.post.call_args.kwargs["timeout"] is LOGIN_TIMEOUT
    assert LOGIN_TIMEOUT.sock_connect == CONNECT_TIMEOUT


async def test_ssh_tcp_connect_has_its_own_limit(no_ssh_socket) -> None:
    """The TCP connect gets CONNECT_TIMEOUT, the key exchange keeps 10 s."""
    client = SshClient(MagicMock(), MagicMock(), host=HOST, username="u", password="p")

    with patch("paramiko.SSHClient") as ssh:
        await client.connect()

    no_ssh_socket.assert_called_once_with((HOST, client.port), CONNECT_TIMEOUT)
    kwargs = ssh.return_value.connect.call_args.kwargs
    assert kwargs["sock"] is no_ssh_socket.return_value
    assert kwargs["timeout"] == 10


async def test_ubus_login_skipped_when_redirect_probe_cannot_connect() -> None:
    """The login goes to the address the probe could not reach, so it is skipped."""
    client = UbusClient(MagicMock(), MagicMock(), host=HOST, username="u", password="p")
    client.session.get = MagicMock(
        side_effect=aiohttp.ConnectionTimeoutError("Connection timeout to host")
    )

    with pytest.raises(UbusTimeoutError):
        await client.connect()

    client.session.post.assert_not_called()


@pytest.mark.parametrize(
    ("done_before_hang", "reported"),
    [
        ([], False),
        ([DiagnosticResult("LuCI Session", "PASS", "ok")], False),
        ([DiagnosticResult("Router Web Server", "FAIL", "refused")], True),
    ],
)
async def test_slow_diagnostics_keep_the_problems_found(
    hass, done_before_hang, reported
) -> None:
    """Diagnostics that hang report the checks done so far if one found a problem."""
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    client = MagicMock(disconnect=AsyncMock())
    client.connect = AsyncMock(side_effect=UbusConnectionError("unreachable"))

    async def hang(results):
        results.extend(done_before_hang)
        await asyncio.Event().wait()

    client.perform_diagnostics = hang

    with (
        patch(
            "custom_components.openwrt.config_flow.create_client", return_value=client
        ),
        patch("custom_components.openwrt.flows.auth.DIAGNOSTICS_TIMEOUT", 0),
        patch(
            "custom_components.openwrt.flows.auth.translation.async_get_translations",
            AsyncMock(return_value={}),
        ),
    ):
        error = await flow._test_connection({"host": HOST, "username": "root"})

    assert error == "cannot_connect"
    if reported:
        assert "Router Web Server" in flow._diagnostic_report
        assert "remaining checks were skipped" in flow._diagnostic_report
    else:
        assert flow._diagnostic_report is None
