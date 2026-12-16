# mypy: disable-error-code="attr-defined"
"""Show a progress dialog while a slow flow step runs."""

from __future__ import annotations

import asyncio
import inspect
import logging
from collections.abc import Callable, Coroutine
from typing import Any

from homeassistant.config_entries import ConfigFlowResult

_LOGGER = logging.getLogger(__name__)

# The step a finished task goes on to, called without arguments once the flow
# is back in charge. Bind arguments with functools.partial or a lambda.
type NextStep = Callable[[], Any]


async def _finish(task: asyncio.Task[NextStep]) -> NextStep:
    """Wait for task without letting a cancellation reach it."""
    return await asyncio.shield(task)


class ProgressFlowMixin:
    """Run a slow step in a background task while the dialog shows progress.

    A slow step returns ``await self._async_progress(step_id, work)``. Home
    Assistant calls that step again when work is done, and the dialog then
    moves on to the step work returned.
    """

    _progress_task: asyncio.Task[NextStep] | None = None

    async def _async_progress(
        self,
        step_id: str,
        work: Callable[[], Coroutine[Any, Any, NextStep]],
        *,
        shield: bool = False,
    ) -> ConfigFlowResult:
        """Start work on the first call, then show progress until it is done.

        Closing the dialog cancels the task. Work that changes the router passes
        shield, so it still runs to the end, as it did while the form waited.
        """
        if self._progress_task is None:
            task = self.hass.async_create_task(work(), f"openwrt {step_id}")
            if shield:
                task = self.hass.async_create_task(_finish(task), f"openwrt {step_id}")
            self._progress_task = task
        if not self._progress_task.done():
            return self.async_show_progress(
                step_id=step_id,
                progress_action=step_id,
                progress_task=self._progress_task,
            )
        return self.async_show_progress_done(next_step_id="progress_done")

    async def async_step_progress_done(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Go on to the step the finished task picked."""
        task, self._progress_task = self._progress_task, None
        try:
            next_step = task.result()
        except Exception:
            # Without this the flow would stay on a step that has no task left
            _LOGGER.exception("The %s step failed", task.get_name())
            return self.async_abort(reason="unknown")
        result = next_step()
        if inspect.isawaitable(result):
            result = await result
        return result
