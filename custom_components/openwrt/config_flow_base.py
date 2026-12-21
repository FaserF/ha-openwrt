# mypy: disable-error-code="attr-defined,unused-ignore,arg-type,return-value,no-redef"
"""Reusable Home Assistant ConfigFlow & OptionsFlow base patterns.

Includes Supervisor/Zeroconf discovery helpers, progress dialog & retry menu
helpers, standardized error mapping, and runtime-introspected Privacy & Data
Transparency onboarding.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any

try:
    import probatio as vol
except ImportError:
    import voluptuous as vol
try:
    from homeassistant import config_entries
    from homeassistant.helpers.selector import (
        BooleanSelector,
        NumberSelector,
        NumberSelectorConfig,
        NumberSelectorMode,
    )
except ImportError:  # Standalone / test environments without Home Assistant installed

    class _FallbackConfigFlow:
        def __init_subclass__(cls, **kwargs: Any) -> None:
            pass

    class _FallbackOptionsFlow:
        config_entry: Any = None

    class _FallbackConfigEntries:
        ConfigFlow = _FallbackConfigFlow
        OptionsFlow = _FallbackOptionsFlow
        ConfigFlowResult = dict
        SOURCE_IMPORT = "import"

    class _FallbackSelector:
        def __init__(self, config: Any = None) -> None:
            self.config = config

        def __call__(self, value: Any) -> Any:
            return value

    class _FallbackNumberSelectorMode:
        BOX = "box"

    config_entries = _FallbackConfigEntries()  # type: ignore[assignment,misc]
    BooleanSelector = _FallbackSelector  # type: ignore[assignment,misc]
    NumberSelector = _FallbackSelector  # type: ignore[assignment,misc]
    NumberSelectorConfig = dict  # type: ignore[assignment,misc]
    NumberSelectorMode = _FallbackNumberSelectorMode  # type: ignore[assignment,misc]

if __package__:
    from . import config_flow_helpers as _cf_helpers
else:
    import importlib.util as _importlib_util
    import sys as _sys

    _helpers_path = Path(__file__).with_name("config_flow_helpers.py")
    _helpers_spec = _importlib_util.spec_from_file_location(
        "config_flow_helpers", _helpers_path
    )
    if _helpers_spec is None or _helpers_spec.loader is None:
        raise ImportError(f"Could not load {_helpers_path}")
    _cf_helpers = _importlib_util.module_from_spec(_helpers_spec)
    _sys.modules["config_flow_helpers"] = _cf_helpers
    _helpers_spec.loader.exec_module(_cf_helpers)

CONF_PRIVACY_ACCEPTED = _cf_helpers.CONF_PRIVACY_ACCEPTED
PRIVACY_TRANSLATIONS = _cf_helpers.PRIVACY_TRANSLATIONS
_extract_destinations = _cf_helpers._extract_destinations
_extract_frequency = _cf_helpers._extract_frequency
_extract_host = _cf_helpers._extract_host
_extract_storage = _cf_helpers._extract_storage
_format_interval = _cf_helpers._format_interval
_read_manifest = _cf_helpers._read_manifest
async_ensure_application_credentials = _cf_helpers.async_ensure_application_credentials
build_panel_deep_link = _cf_helpers.build_panel_deep_link
build_privacy_summary = _cf_helpers.build_privacy_summary
discover_companion_entries = _cf_helpers.discover_companion_entries
is_hassio_environment = _cf_helpers.is_hassio_environment
map_connection_error = _cf_helpers.map_connection_error
normalize_hassio_discovery = _cf_helpers.normalize_hassio_discovery
probe_candidate_hosts = _cf_helpers.probe_candidate_hosts
read_local_api_token = _cf_helpers.read_local_api_token

_LOGGER = logging.getLogger(__name__)

# The step a finished task goes on to, called without arguments once the flow
# is back in charge. Bind arguments with functools.partial or a lambda.
type NextStep = Callable[[], Any]


async def _finish(task: asyncio.Task[NextStep]) -> NextStep:
    """Wait for task without letting a cancellation reach it."""
    return await asyncio.shield(task)


class ProgressFlowMixin:
    """Run a slow step in a background task while the dialog shows progress."""

    _progress_task: asyncio.Task[NextStep] | None = None

    async def async_run_progress(
        self,
        step_id: str,
        work: Callable[[], Coroutine[Any, Any, NextStep]],
        *,
        shield: bool = False,
        task_name: str | None = None,
        description_placeholders: dict[str, str] | None = None,
    ) -> config_entries.ConfigFlowResult:
        """Start work on the first call, then show progress until it is done."""
        if self._progress_task is None:
            name = task_name or f"{getattr(self, 'handler', 'integration')} {step_id}"
            task = self.hass.async_create_task(work(), name)
            if shield:
                task = self.hass.async_create_task(_finish(task), name)
            self._progress_task = task
        if not self._progress_task.done():
            kwargs: dict[str, Any] = {
                "step_id": step_id,
                "progress_action": step_id,
                "progress_task": self._progress_task,
            }
            if description_placeholders is not None:
                kwargs["description_placeholders"] = description_placeholders
            return self.async_show_progress(**kwargs)
        return self.async_show_progress_done(next_step_id="progress_done")

    async def _async_progress(
        self,
        step_id: str,
        work: Callable[[], Coroutine[Any, Any, NextStep]],
        *,
        shield: bool = False,
        description_placeholders: dict[str, str] | None = None,
    ) -> config_entries.ConfigFlowResult:
        """Compatibility alias for async_run_progress."""
        return await self.async_run_progress(
            step_id,
            work,
            shield=shield,
            description_placeholders=description_placeholders,
        )

    async def async_step_progress_done(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Go on to the step the finished task picked."""
        task, self._progress_task = self._progress_task, None
        if task is None:
            return self.async_abort(reason="unknown")
        try:
            next_step = task.result()
        except Exception:
            _LOGGER.exception("The %s step failed", task.get_name())
            return self.async_abort(reason="unknown")
        result = next_step()
        if inspect.isawaitable(result):
            result = await result
        return result

    def async_show_retry_menu(
        self,
        step_id: str,
        retry_step: str,
        back_step: str,
        *,
        description_placeholders: dict[str, str] | None = None,
    ) -> config_entries.ConfigFlowResult:
        """Show a standardized Retry/Back menu instead of an empty submit form."""
        kwargs: dict[str, Any] = {
            "step_id": step_id,
            "menu_options": [retry_step, back_step],
        }
        if description_placeholders is not None:
            kwargs["description_placeholders"] = description_placeholders
        return self.async_show_menu(**kwargs)


class BaseConfigFlow(ProgressFlowMixin, config_entries.ConfigFlow):
    """Shared ConfigFlow base with progress, privacy onboarding, and error helpers."""

    PRIVACY_STEP_ENABLED: bool = True
    PRIVACY_REQUIRE_ACKNOWLEDGE: bool = True

    def _package_dir(self) -> Path | None:
        """Resolve the integration's package directory for runtime introspection."""
        module = __import__(self.__class__.__module__, fromlist=["__file__"])
        mod_file = getattr(module, "__file__", None)
        return Path(mod_file).resolve().parent if mod_file else None

    def with_privacy_checkbox(
        self, schema: vol.Schema, default: bool = False
    ) -> vol.Schema:
        """Append the mandatory privacy acknowledgement checkbox to a single-step schema."""
        if not (self.PRIVACY_STEP_ENABLED and self.PRIVACY_REQUIRE_ACKNOWLEDGE):
            return schema
        return schema.extend(
            {
                vol.Required(CONF_PRIVACY_ACCEPTED, default=default): BooleanSelector(),
            }
        )

    async def async_finish_with_privacy(
        self,
        title: str,
        data: dict[str, Any],
        *,
        options: dict[str, Any] | None = None,
        inline_accepted: bool | None = None,
        scan_interval_seconds: int | None = None,
        extra_hosts: list[str] | None = None,
        data_scope: str | None = None,
    ) -> config_entries.ConfigFlowResult:
        """Create the config entry or route through the dynamic privacy step."""
        clean_data = {k: v for k, v in data.items() if k != CONF_PRIVACY_ACCEPTED}
        is_import = (getattr(self, "context", None) or {}).get("source") == getattr(
            config_entries, "SOURCE_IMPORT", "import"
        )
        if not self.PRIVACY_STEP_ENABLED or inline_accepted is True or is_import:
            kwargs: dict[str, Any] = {"title": title, "data": clean_data}
            if options is not None:
                kwargs["options"] = options
            return self.async_create_entry(**kwargs)

        self._privacy_pending: dict[str, Any] = {
            "title": title,
            "data": clean_data,
            "options": options,
            "scan_interval_seconds": scan_interval_seconds,
            "extra_hosts": extra_hosts,
            "data_scope": data_scope,
        }
        return await self.async_step_privacy()

    async def async_step_privacy(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Display runtime-introspected data-processing summary and optional/mandatory consent."""
        pending = getattr(self, "_privacy_pending", None) or {}
        errors: dict[str, str] = {}

        if user_input is not None:
            accepted = bool(user_input.get(CONF_PRIVACY_ACCEPTED, False))
            if self.PRIVACY_REQUIRE_ACKNOWLEDGE and not accepted:
                errors["base"] = "privacy_required"
            else:
                kwargs: dict[str, Any] = {
                    "title": pending.get("title") or "Integration",
                    "data": pending.get("data") or {},
                }
                if pending.get("options") is not None:
                    kwargs["options"] = pending["options"]
                return self.async_create_entry(**kwargs)

        placeholders = build_privacy_summary(
            self._package_dir(),
            pending.get("data") or {},
            extra_hosts=pending.get("extra_hosts"),
            scan_interval_seconds=pending.get("scan_interval_seconds"),
            data_scope=pending.get("data_scope"),
        )
        schema = (
            vol.Schema(
                {vol.Required(CONF_PRIVACY_ACCEPTED, default=False): BooleanSelector()}
            )
            if self.PRIVACY_REQUIRE_ACKNOWLEDGE
            else vol.Schema({})
        )
        return self.async_show_form(
            step_id="privacy",
            data_schema=schema,
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_reconfigure_entry(
        self,
        data_updates: dict[str, Any],
        *,
        title: str | None = None,
    ) -> config_entries.ConfigFlowResult:
        """Update an existing config entry during reconfigure and reload."""
        entry = self._get_reconfigure_entry()
        kwargs: dict[str, Any] = {"data_updates": data_updates}
        if title is not None:
            kwargs["title"] = title
        return self.async_update_reload_and_abort(entry, **kwargs)


class BaseOptionsFlow(ProgressFlowMixin, config_entries.OptionsFlow):
    """Shared OptionsFlow base using modern HA self.config_entry."""

    def get_option(self, key: str, default: Any = None) -> Any:
        """Read option with fallback to config_entry.data and default."""
        return self.config_entry.options.get(
            key, self.config_entry.data.get(key, default)
        )

    def build_scan_interval_field(
        self,
        key: str = "scan_interval",
        default: int = 300,
        min_val: int = 30,
        max_val: int = 86400,
    ) -> tuple[Any, Any]:
        """Return a standardized (vol.Optional, NumberSelector) pair for polling intervals."""
        current = int(self.get_option(key, default))
        return (
            vol.Optional(key, default=current),
            NumberSelector(
                NumberSelectorConfig(
                    min=min_val,
                    max=max_val,
                    step=10,
                    mode=NumberSelectorMode.BOX,
                )
            ),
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
        """Return reusable OptionsFlow schema fields for flexible timeout/backoff/polling tuning."""
        fields: dict[Any, Any] = {}
        if include_scan_interval:
            k, v = self.build_scan_interval_field(
                default=default_scan_interval,
                min_val=min_scan_interval,
                max_val=max_scan_interval,
            )
            fields[k] = v
        fields[
            vol.Optional(
                "request_timeout",
                default=float(
                    self.get_option("request_timeout", default_request_timeout)
                ),
            )
        ] = NumberSelector(
            NumberSelectorConfig(min=1, max=120, step=1, mode=NumberSelectorMode.BOX)
        )
        fields[
            vol.Optional(
                "startup_timeout",
                default=float(
                    self.get_option("startup_timeout", default_startup_timeout)
                ),
            )
        ] = NumberSelector(
            NumberSelectorConfig(min=1, max=60, step=1, mode=NumberSelectorMode.BOX)
        )
        fields[
            vol.Optional(
                "max_backoff",
                default=int(self.get_option("max_backoff", default_max_backoff)),
            )
        ] = NumberSelector(
            NumberSelectorConfig(
                min=30, max=86400, step=30, mode=NumberSelectorMode.BOX
            )
        )
        return fields

    def build_entity_hygiene_schema(
        self,
        *,
        include_pruning: bool = False,
        default_ttl_hours: float = 24.0,
    ) -> dict[Any, Any]:
        """Return reusable OptionsFlow schema fields for attribute hygiene & stale entity pruning."""
        fields: dict[Any, Any] = {
            vol.Optional(
                "keep_empty_attributes",
                default=bool(self.get_option("keep_empty_attributes", False)),
            ): BooleanSelector(),
        }
        if include_pruning:
            fields[
                vol.Optional(
                    "prune_stale_entities",
                    default=bool(self.get_option("prune_stale_entities", True)),
                )
            ] = BooleanSelector()
            fields[
                vol.Optional(
                    "stale_entity_ttl_hours",
                    default=float(
                        self.get_option("stale_entity_ttl_hours", default_ttl_hours)
                    ),
                )
            ] = NumberSelector(
                NumberSelectorConfig(
                    min=0, max=720, step=1, mode=NumberSelectorMode.BOX
                )
            )
        return fields


__all__ = [
    "CONF_PRIVACY_ACCEPTED",
    "PRIVACY_TRANSLATIONS",
    "BaseConfigFlow",
    "BaseOptionsFlow",
    "NextStep",
    "ProgressFlowMixin",
    "async_ensure_application_credentials",
    "build_panel_deep_link",
    "build_privacy_summary",
    "discover_companion_entries",
    "is_hassio_environment",
    "map_connection_error",
    "normalize_hassio_discovery",
    "probe_candidate_hosts",
    "read_local_api_token",
]
