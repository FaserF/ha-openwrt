# mypy: disable-error-code="attr-defined,unused-ignore,arg-type,return-value,no-redef"
"""Smart threshold progress dialog mixin for Home Assistant ConfigFlow & OptionsFlow."""

from __future__ import annotations

import asyncio
import inspect
import logging
from collections.abc import Callable, Coroutine
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from homeassistant import config_entries

_LOGGER = logging.getLogger(__name__)
type NextStep = Callable[[], Any]


async def _finish(task: asyncio.Task[NextStep]) -> NextStep:
    return await asyncio.shield(task)


async def _invoke_next_step(next_step: NextStep) -> Any:
    result = next_step()
    return await result if inspect.isawaitable(result) else result


class ProgressFlowMixin:
    """Run slow flow steps in the background with a fast-path threshold to avoid flicker."""

    _progress_task: asyncio.Task[NextStep] | None = None
    _progress_on_error: Callable[[Exception], Any] | None = None

    async def async_run_progress(
        self,
        step_id: str,
        work: Callable[[], Coroutine[Any, Any, NextStep]],
        *,
        shield: bool = False,
        fast_timeout: float = 0.4,
        task_name: str | None = None,
        description_placeholders: dict[str, str] | None = None,
        on_error: Callable[[Exception], Any] | None = None,
    ) -> config_entries.ConfigFlowResult:
        """Start work; finish instantly if under fast_timeout, else show HA progress dialog."""
        if self._progress_task is None:
            name = task_name or f"{getattr(self, 'handler', 'integration')} {step_id}"
            self._progress_on_error = on_error

            async def _runner() -> NextStep:
                if shield:
                    return await asyncio.shield(asyncio.create_task(work()))
                return await work()

            self._progress_task = self.hass.async_create_task(_runner(), name)
            if fast_timeout > 0:
                try:
                    next_step = await asyncio.wait_for(
                        asyncio.shield(self._progress_task), timeout=fast_timeout
                    )
                except TimeoutError:
                    _LOGGER.debug(
                        "Fast timeout (%.2fs) elapsed for step %s; showing progress",
                        fast_timeout,
                        name,
                    )
                except Exception as exc:  # noqa: BLE001
                    self._progress_task = None
                    handler, self._progress_on_error = self._progress_on_error, None
                    if handler is not None:
                        res = handler(exc)
                        return await res if inspect.isawaitable(res) else res
                    _LOGGER.exception("The %s step failed", name)
                    return self.async_abort(reason="unknown")
                else:
                    self._progress_task = None
                    self._progress_on_error = None
                    return await _invoke_next_step(next_step)

        if not self._progress_task.done():
            kw: dict[str, Any] = {
                "step_id": step_id,
                "progress_action": step_id,
                "progress_task": self._progress_task,
            }
            if description_placeholders is not None:
                kw["description_placeholders"] = description_placeholders
            return self.async_show_progress(**kw)
        return self.async_show_progress_done(next_step_id="progress_done")

    async def _async_progress(
        self,
        step_id: str,
        work: Callable[[], Coroutine[Any, Any, NextStep]],
        **kwargs: Any,
    ) -> config_entries.ConfigFlowResult:
        """Compatibility alias for async_run_progress (defaults to immediate progress dialog)."""
        kwargs.setdefault("fast_timeout", 0.0)
        return await self.async_run_progress(step_id, work, **kwargs)

    async def async_step_progress_done(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Go on to the step the finished task picked."""
        task, self._progress_task = self._progress_task, None
        handler, self._progress_on_error = self._progress_on_error, None
        if task is None:
            return self.async_abort(reason="unknown")
        try:
            next_step = task.result()
        except Exception as exc:  # noqa: BLE001
            if handler is not None:
                res = handler(exc)
                return await res if inspect.isawaitable(res) else res
            _LOGGER.exception("The %s step failed", task.get_name())
            return self.async_abort(reason="unknown")
        return await _invoke_next_step(next_step)

    def async_show_retry_menu(
        self,
        step_id: str,
        retry_step: str,
        back_step: str,
        *,
        description_placeholders: dict[str, str] | None = None,
    ) -> config_entries.ConfigFlowResult:
        """Show a standardized Retry/Back menu instead of an empty submit form."""
        kw: dict[str, Any] = {
            "step_id": step_id,
            "menu_options": [retry_step, back_step],
        }
        if description_placeholders is not None:
            kw["description_placeholders"] = description_placeholders
        return self.async_show_menu(**kw)


class OptionsSchemaMixin:
    """Reusable OptionsFlow field & schema builders (imported by BaseOptionsFlow)."""

    def _opt_num(
        self, key: str, default: float, min_val: float, max_val: float, **kw: Any
    ) -> tuple[Any, Any]:
        import voluptuous as vol

        from . import config_flow_helpers as _cf_helpers

        as_int = kw.pop("as_int", False)
        val = (
            int(self.get_option(key, default))  # type: ignore[attr-defined]
            if as_int
            else float(self.get_option(key, default))  # type: ignore[attr-defined]
        )
        return vol.Optional(key, default=val), _cf_helpers.build_number_selector(
            min_val, max_val, **kw
        )

    def _opt_bool(self, key: str, default: bool = False) -> tuple[Any, Any]:
        import voluptuous as vol

        from . import config_flow_helpers as _cf_helpers

        val = bool(self.get_option(key, default))  # type: ignore[attr-defined]
        return vol.Optional(key, default=val), _cf_helpers.build_boolean_selector()

    def build_scan_interval_field(
        self,
        key: str = "scan_interval",
        default: int = 300,
        min_val: int = 30,
        max_val: int = 86400,
        unit: str | None = "s",
    ) -> tuple[Any, Any]:
        return self._opt_num(
            key, default, min_val, max_val, step=10, unit=unit, as_int=True
        )

    def build_runtime_tuning_schema(
        self,
        *,
        default_scan_interval: int = 300,
        min_scan_interval: int = 30,
        max_scan_interval: int = 86400,
        default_request_timeout: float = 15.0,
        default_startup_timeout: float = 8.0,
        default_max_backoff: int = 300,
        include_scan_interval: bool = True,
    ) -> dict[Any, Any]:
        from . import config_flow_selectors as _cf_selectors

        return _cf_selectors.build_runtime_tuning_schema_from(
            self._opt_num,
            self.build_scan_interval_field,
            default_scan_interval=default_scan_interval,
            min_scan_interval=min_scan_interval,
            max_scan_interval=max_scan_interval,
            default_request_timeout=default_request_timeout,
            default_startup_timeout=default_startup_timeout,
            default_max_backoff=default_max_backoff,
            include_scan_interval=include_scan_interval,
        )

    def build_entity_hygiene_schema(
        self, *, include_pruning: bool = False, default_ttl_hours: float = 24.0
    ) -> dict[Any, Any]:
        from . import config_flow_selectors as _cf_selectors

        return _cf_selectors.build_entity_hygiene_schema_from(
            self._opt_bool,
            self._opt_num,
            include_pruning=include_pruning,
            default_ttl_hours=default_ttl_hours,
        )
