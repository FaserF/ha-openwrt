"""A router that cannot be reached gets a quick answer, not a round of retries."""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import pytest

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

    results = await client.perform_diagnostics()

    # LuCI also reports the missing session, which the repair step relies on.
    assert [r.name for r in results][1:] in ([], ["LuCI Session"])
    assert "refused" in results[0].message
    client.session.post.assert_not_called()
    client.session.get.assert_not_called()
    client.execute_command.assert_not_awaited()
    client._exec.assert_not_awaited()


async def test_ubus_login_skipped_when_redirect_probe_cannot_connect() -> None:
    """The login goes to the address the probe could not reach, so it is skipped."""
    client = UbusClient(MagicMock(), MagicMock(), host=HOST, username="u", password="p")
    client.session.get = MagicMock(
        side_effect=aiohttp.ConnectionTimeoutError("Connection timeout to host")
    )

    with pytest.raises(UbusTimeoutError):
        await client.connect()

    client.session.post.assert_not_called()


async def test_slow_diagnostics_give_up_and_report_the_error(hass) -> None:
    """Diagnostics that hang end with the plain error instead of a report."""
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    client = MagicMock(disconnect=AsyncMock())
    client.connect = AsyncMock(side_effect=UbusConnectionError("unreachable"))
    client.perform_diagnostics = AsyncMock(side_effect=asyncio.Event().wait)

    real_timeout = asyncio.timeout

    with (
        patch(
            "custom_components.openwrt.config_flow.create_client", return_value=client
        ),
        patch(
            "asyncio.timeout",
            side_effect=lambda delay: real_timeout(0 if delay == 15 else delay),
        ),
    ):
        error = await flow._test_connection({"host": HOST, "username": "root"})

    assert error == "cannot_connect"
    assert flow._diagnostic_report is None
