"""Slow flow steps run in a background task while the dialog shows progress."""

from __future__ import annotations

import ast
import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.config_entries import ConfigFlow

from custom_components.openwrt.config_flow import OpenWrtConfigFlow
from custom_components.openwrt.flows.progress import ProgressFlowMixin


class SlowFlow(ProgressFlowMixin, ConfigFlow):
    """A flow with one slow step that waits until the test lets it finish."""

    def __init__(self, *, shield: bool = False) -> None:
        super().__init__()
        self.hass = MagicMock()
        self.hass.async_create_task.side_effect = lambda coro, *args, **kwargs: (
            asyncio.get_running_loop().create_task(coro)
        )
        self.shield = shield
        self.release = asyncio.Event()
        self.runs = 0
        self.finished = False
        self.cancelled = False

    async def async_step_slow(self, user_input=None):
        return await self._async_progress("slow", self._async_work, shield=self.shield)

    async def _async_work(self):
        self.runs += 1
        try:
            await self.release.wait()
        except asyncio.CancelledError:
            self.cancelled = True
            raise
        self.finished = True
        return self._async_next

    async def _async_next(self):
        return self.async_show_form(step_id="next")


async def test_progress_runs_the_work_once_and_goes_on() -> None:
    """Steps called while the work runs show progress; the next one goes on."""
    flow = SlowFlow()

    first = await flow.async_step_slow()
    await asyncio.sleep(0)
    assert first["type"] == "SHOW_PROGRESS"
    assert first["step_id"] == first["progress_action"] == "slow"
    # Home Assistant calls the step again when the task finishes, and the
    # frontend may ask before that
    again = await flow.async_step_slow()
    assert again["progress_task"] is first["progress_task"]
    assert flow.runs == 1

    flow.release.set()
    await first["progress_task"]
    done = await flow.async_step_slow()
    assert done == {"type": "SHOW_PROGRESS_DONE", "step_id": "progress_done"}

    result = await flow.async_step_progress_done()
    assert result["step_id"] == "next"
    # A retry starts the work again
    assert flow._progress_task is None
    assert (await flow.async_step_slow())["type"] == "SHOW_PROGRESS"
    await flow._progress_task
    assert flow.runs == 2


async def test_failed_work_aborts_the_flow(caplog) -> None:
    """Work that raises ends the flow instead of leaving it on a dead step."""
    flow = SlowFlow()

    async def broken():
        raise RuntimeError("boom")

    first = await flow._async_progress("slow", broken)
    await asyncio.wait({first["progress_task"]})
    result = await flow.async_step_progress_done()

    assert result["type"] == "ABORT"
    assert result["reason"] == "unknown"
    assert "boom" in caplog.text
    assert flow._progress_task is None


async def test_closing_the_flow_cancels_the_work() -> None:
    """Removing the flow cancels its progress task, and with it the work."""
    flow = SlowFlow()
    task = (await flow.async_step_slow())["progress_task"]
    await asyncio.sleep(0)

    task.cancel()  # what FlowHandler.async_cancel_progress_task does
    with pytest.raises(asyncio.CancelledError):
        await task

    assert flow.cancelled
    assert not flow.finished


async def test_closing_the_flow_lets_shielded_work_finish() -> None:
    """Work that changes the router finishes even if the dialog is closed."""
    flow = SlowFlow(shield=True)
    task = (await flow.async_step_slow())["progress_task"]
    await asyncio.sleep(0)

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not flow.cancelled

    flow.release.set()
    for _ in range(3):
        await asyncio.sleep(0)
    assert flow.finished
    assert not flow.cancelled


@pytest.fixture
def login_flow(hass) -> OpenWrtConfigFlow:
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow._data = {"host": "192.0.2.1", "connection_type": "ubus"}
    return flow


@pytest.mark.parametrize("form", ["credentials", "ssh"])
async def test_failed_login_goes_back_to_its_form(login_flow, run_step, form) -> None:
    """A failed connection test shows the form again, and a retry goes on."""
    login = {"username": "root", "password": "wrong"}
    with (
        patch.object(
            login_flow, "_test_connection", AsyncMock(return_value="invalid_auth")
        ),
        patch.object(login_flow, "_async_set_unique_id_and_check", AsyncMock()),
    ):
        step = getattr(login_flow, f"async_step_{form}")
        result = await run_step(login_flow, step(login))

    assert result["step_id"] == form
    assert result["errors"] == {"base": "invalid_auth"}

    with (
        patch.object(login_flow, "_test_connection", AsyncMock(return_value=None)),
        patch.object(
            login_flow, "_async_set_unique_id_and_check", AsyncMock()
        ) as set_unique_id,
    ):
        result = await run_step(login_flow, step({**login, "password": "right"}))

    assert result["step_id"] == "provision_user"
    set_unique_id.assert_awaited_once()


async def test_unreachable_router_shows_diagnostics(login_flow, run_step) -> None:
    """When the connection test produced a report, the diagnostics step shows it."""

    async def unreachable(data):
        login_flow._diagnostic_report = "Port 80: closed"
        return "cannot_connect"

    with (
        patch.object(login_flow, "_test_connection", side_effect=unreachable),
        patch(
            "custom_components.openwrt.config_flow.translation.async_get_translations",
            AsyncMock(return_value={}),
        ),
    ):
        result = await run_step(
            login_flow,
            login_flow.async_step_credentials({"username": "root", "password": "x"}),
        )

    assert result["step_id"] == "diagnostics"
    assert result["description_placeholders"]["report"] == "Port 80: closed"


async def test_new_login_that_never_works_goes_back_to_provisioning(
    login_flow, run_step
) -> None:
    """In the setup, a new login the router never accepts leads back to the choice."""
    login_flow._generated_password = "generated"
    login_flow._homeassistant_user_exists = True
    with (
        patch.object(
            login_flow,
            "_async_wait_for_new_user",
            AsyncMock(return_value="invalid_auth"),
        ),
    ):
        result = await run_step(
            login_flow, login_flow.async_step_display_new_user({"use_new_user": True})
        )

    assert result["step_id"] == "provision_user"
    assert result["errors"] == {"base": "invalid_auth"}
    assert login_flow._data["username"] == "homeassistant"


def test_only_router_changing_steps_are_shielded() -> None:
    """Closing the dialog must not cancel work that changes the router."""
    flows = Path(__file__).parents[1] / "custom_components" / "openwrt" / "flows"
    shielded, plain = set(), set()
    for path in flows.glob("*.py"):
        for call in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if getattr(getattr(call, "func", None), "attr", None) != "_async_progress":
                continue
            flag = any(
                kw.arg == "shield" and getattr(kw.value, "value", None) is True
                for kw in call.keywords
            )
            (shielded if flag else plain).add(call.args[0].value)
    assert shielded == {
        "do_provision",
        "run_repair",
        "do_deploy_mqtt_presence",
        "options_do_deploy_mqtt_presence",
        "options_do_redeploy_user",
    }
    assert plain == {"discovery", "test_connection", "wait_new_user"}


async def test_deployment_saves_the_entry_even_if_the_dialog_closes(login_flow) -> None:
    """The shielded work saves the entry itself: a closed dialog never resumes."""
    saved = MagicMock(name="saved")
    create_entry = AsyncMock(return_value=saved)
    with (
        patch.object(login_flow, "_create_entry", create_entry),
        patch(
            "custom_components.openwrt.flows.features._build_mqtt_deploy_args",
            return_value=({}, [], 0),
        ),
        patch(
            "custom_components.openwrt.flows.features.create_client",
            MagicMock(return_value=AsyncMock()),
        ),
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_deploy_mqtt_presence",
            AsyncMock(return_value=(True, None)),
        ),
    ):
        next_step = await login_flow._async_deploy_mqtt_presence()

    create_entry.assert_awaited_once()
    assert next_step() is saved
