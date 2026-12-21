# mypy: disable-error-code="attr-defined,unused-ignore,arg-type,return-value,no-redef"
"""Reusable Home Assistant ConfigFlow & OptionsFlow base patterns.

Includes smart threshold progress dialogs, parallel discovery & lookup caching,
dynamic package-scoped external API start screens, auto-mode Privacy onboarding,
and modern BaseOptionsFlow with collapsible sections & categorized menus.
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
except ImportError:  # Standalone / test environments without Home Assistant installed

    class _FallbackConfigFlow:
        def __init_subclass__(cls, **kwargs: Any) -> None:
            pass

    class _FallbackOptionsFlow:
        config_entry: Any = None

    class _FallbackConfigEntries:
        ConfigFlow = _FallbackConfigFlow
        OptionsFlow = _FallbackOptionsFlow
        OptionsFlowWithReload = _FallbackOptionsFlow
        ConfigFlowResult = dict
        SOURCE_IMPORT = "import"

    config_entries = _FallbackConfigEntries()  # type: ignore[assignment,misc]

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

for _sym in _cf_helpers.__all__:
    globals()[_sym] = getattr(_cf_helpers, _sym)

_LOGGER = logging.getLogger(__name__)
type NextStep = Callable[[], Any]
_OPTIONS_FLOW_BASE = getattr(
    config_entries, "OptionsFlowWithReload", config_entries.OptionsFlow
)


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
                    pass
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


class BaseConfigFlow(ProgressFlowMixin, config_entries.ConfigFlow):
    """Shared ConfigFlow base with dynamic start screen, smart progress, and auto privacy."""

    PRIVACY_MODE: str = "auto"  # "auto" | "required" | "banner_only" | "off"
    PRIVACY_STEP_ENABLED: bool = True
    PRIVACY_REQUIRE_ACKNOWLEDGE: bool = True

    def _package_dir(self) -> Path | None:
        mod = __import__(self.__class__.__module__, fromlist=["__file__"])
        mod_file = getattr(mod, "__file__", None)
        return Path(mod_file).resolve().parent if mod_file else None

    def _flow_language(self) -> str:
        cfg = getattr(getattr(self, "hass", None), "config", None)
        lang = str(getattr(cfg, "language", "en") or "en").lower()
        return "de" if lang.startswith("de") else "en"

    def build_start_screen_placeholders(self, **kwargs: Any) -> dict[str, str]:
        """Build dynamic start-screen placeholders with package-scoped external API list."""
        custom = kwargs.pop("custom_placeholders", None)
        summary = _cf_helpers.build_start_screen_summary(
            self._package_dir(), lang=self._flow_language(), **kwargs
        )
        if custom:
            summary.update(custom)
        return summary

    def _with_user_placeholders(
        self, step_id: str | None, placeholders: dict[str, str] | None
    ) -> dict[str, str] | None:
        if step_id != "user":
            return placeholders
        return self.build_start_screen_placeholders(custom_placeholders=placeholders)

    def async_show_form(
        self, *, step_id: str | None = None, data_schema: Any = None, **kwargs: Any
    ) -> config_entries.ConfigFlowResult:
        if step_id == "user":
            kwargs["description_placeholders"] = self._with_user_placeholders(
                step_id, kwargs.get("description_placeholders")
            )
        return super().async_show_form(
            step_id=step_id, data_schema=data_schema, **kwargs
        )

    def async_show_menu(
        self, *, step_id: str | None = None, menu_options: Any = None, **kwargs: Any
    ) -> config_entries.ConfigFlowResult:
        if step_id == "user":
            kwargs["description_placeholders"] = self._with_user_placeholders(
                step_id, kwargs.get("description_placeholders")
            )
        return super().async_show_menu(
            step_id=step_id, menu_options=menu_options, **kwargs
        )

    def async_show_start_screen(
        self,
        data_schema: Any = None,
        *,
        step_id: str = "user",
        errors: dict[str, str] | None = None,
        suggested_values: dict[str, Any] | None = None,
        **summary_kw: Any,
    ) -> config_entries.ConfigFlowResult:
        """Render a unified dynamic start screen with external API transparency."""
        schema = data_schema
        if (
            schema is not None
            and suggested_values
            and hasattr(self, "add_suggested_values_to_schema")
        ):
            schema = self.add_suggested_values_to_schema(schema, suggested_values)
        if custom := summary_kw.pop("description_placeholders", None):
            summary_kw["custom_placeholders"] = custom
        return self.async_show_form(
            step_id=step_id,
            data_schema=schema,
            errors=errors,
            description_placeholders=self.build_start_screen_placeholders(**summary_kw),
        )

    def async_show_search_picker(
        self,
        step_id: str,
        options: list[dict[str, str]],
        field_name: str,
        *,
        default: str | None = None,
        allow_manual: bool = False,
        allow_retry: bool = False,
        **kwargs: Any,
    ) -> config_entries.ConfigFlowResult:
        """Display a standardized interactive search-result picker (list selector)."""
        is_de = self._flow_language() == "de"
        items = list(options)
        if allow_retry:
            lbl = "🔍 Neue Suche" if is_de else "🔍 Search again"
            items.append({"value": "__retry__", "label": lbl})
        if allow_manual:
            lbl = "✏️ Manuell eingeben" if is_de else "✏️ Enter manually"
            items.append({"value": "__manual__", "label": lbl})
        first_val = default or (items[0]["value"] if items else "")
        sel = _cf_helpers.build_select_selector(items, mode="list")
        return self.async_show_form(
            step_id=step_id,
            data_schema=vol.Schema({vol.Required(field_name, default=first_val): sel}),
            **kwargs,
        )

    def with_privacy_checkbox(
        self, schema: vol.Schema, default: bool = False
    ) -> vol.Schema:
        """Append the mandatory privacy acknowledgement checkbox to a single-step schema."""
        if not (self.PRIVACY_STEP_ENABLED and self.PRIVACY_REQUIRE_ACKNOWLEDGE):
            return schema
        key = vol.Required(_cf_helpers.CONF_PRIVACY_ACCEPTED, default=default)
        return schema.extend({key: _cf_helpers.build_boolean_selector()})

    def _should_prompt_privacy_step(self) -> bool:
        mode = str(getattr(self, "PRIVACY_MODE", "auto")).lower()
        if not self.PRIVACY_STEP_ENABLED or mode in ("off", "banner_only"):
            return False
        if mode == "required":
            return True
        iot = str(
            _cf_helpers._read_manifest(self._package_dir()).get("iot_class") or ""
        ).lower()
        return not (iot.startswith("local") or iot == "calculated")

    def _create_with_optional(
        self, title: str, data: dict[str, Any], options: dict[str, Any] | None
    ) -> config_entries.ConfigFlowResult:
        kw: dict[str, Any] = {"title": title, "data": data}
        if options is not None:
            kw["options"] = options
        return self.async_create_entry(**kw)

    async def async_finish_with_privacy(
        self,
        title: str,
        data: dict[str, Any],
        *,
        options: dict[str, Any] | None = None,
        inline_accepted: bool | None = None,
        **summary_kw: Any,
    ) -> config_entries.ConfigFlowResult:
        """Create the config entry or route through the dynamic privacy step."""
        clean = {
            k: v for k, v in data.items() if k != _cf_helpers.CONF_PRIVACY_ACCEPTED
        }
        src = (getattr(self, "context", None) or {}).get("source")
        is_import = src == getattr(config_entries, "SOURCE_IMPORT", "import")
        if (
            not self._should_prompt_privacy_step()
            or inline_accepted is True
            or is_import
        ):
            return self._create_with_optional(title, clean, options)
        self._privacy_pending = {
            "title": title,
            "data": clean,
            "options": options,
            **summary_kw,
        }
        return await self.async_step_privacy()

    async def async_step_privacy(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Display runtime-introspected data-processing summary and consent."""
        pending = getattr(self, "_privacy_pending", None) or {}
        errors: dict[str, str] = {}
        if user_input is not None:
            if self.PRIVACY_REQUIRE_ACKNOWLEDGE and not bool(
                user_input.get(_cf_helpers.CONF_PRIVACY_ACCEPTED, False)
            ):
                errors["base"] = "privacy_required"
            else:
                return self._create_with_optional(
                    pending.get("title") or "Integration",
                    pending.get("data") or {},
                    pending.get("options"),
                )
        placeholders = _cf_helpers.build_privacy_summary(
            self._package_dir(),
            pending.get("data") or {},
            extra_hosts=pending.get("extra_hosts"),
            scan_interval_seconds=pending.get("scan_interval_seconds"),
            data_scope=pending.get("data_scope"),
            lang=self._flow_language(),
        )
        req_key = vol.Required(_cf_helpers.CONF_PRIVACY_ACCEPTED, default=False)
        schema = (
            vol.Schema({req_key: _cf_helpers.build_boolean_selector()})
            if self.PRIVACY_REQUIRE_ACKNOWLEDGE
            else vol.Schema({})
        )
        return self.async_show_form(
            step_id="privacy",
            data_schema=schema,
            errors=errors,
            description_placeholders=placeholders,
        )

    def _update_entry_and_abort(
        self,
        entry: Any,
        data_updates: dict[str, Any],
        *,
        title: str | None = None,
        options: dict[str, Any] | None = None,
    ) -> config_entries.ConfigFlowResult:
        kw: dict[str, Any] = {"data_updates": data_updates}
        if title is not None:
            kw["title"] = title
        if options is not None:
            kw["options"] = options
        return self.async_update_reload_and_abort(entry, **kw)

    async def async_reconfigure_entry(
        self, data_updates: dict[str, Any], **kwargs: Any
    ) -> config_entries.ConfigFlowResult:
        return self._update_entry_and_abort(
            self._get_reconfigure_entry(), data_updates, **kwargs
        )

    async def async_reauth_entry(
        self, data_updates: dict[str, Any], **kwargs: Any
    ) -> config_entries.ConfigFlowResult:
        return self._update_entry_and_abort(
            self._get_reauth_entry(), data_updates, **kwargs
        )


class BaseOptionsFlow(ProgressFlowMixin, _OPTIONS_FLOW_BASE):
    """Shared OptionsFlow base with automatic reload, collapsible sections, and menus."""

    def __init__(self, config_entry: Any = None) -> None:
        if config_entry is not None:
            self._legacy_config_entry = config_entry

    @property
    def _entry(self) -> Any:
        try:
            if self.config_entry is not None:
                return self.config_entry
        except (AttributeError, ValueError):
            pass
        return getattr(self, "_legacy_config_entry", None)

    def get_option(self, key: str, default: Any = None) -> Any:
        entry = self._entry
        if entry is None:
            return default
        return entry.options.get(key, entry.data.get(key, default))

    def build_section_schema(
        self,
        sections: dict[str, tuple[dict[Any, Any], bool]],
        *,
        top_fields: dict[Any, Any] | None = None,
    ) -> vol.Schema:
        schema_dict: dict[Any, Any] = dict(top_fields or {})
        for sec_key, (fields, collapsed) in sections.items():
            if fields:
                schema_dict[vol.Required(sec_key)] = _cf_helpers.build_section(
                    vol.Schema(fields), collapsed=collapsed
                )
        return vol.Schema(schema_dict)

    @staticmethod
    def flatten_section_input(
        user_input: dict[str, Any], *, section_keys: set[str] | None = None
    ) -> dict[str, Any]:
        flat: dict[str, Any] = {}
        for key, val in user_input.items():
            if isinstance(val, dict) and (section_keys is None or key in section_keys):
                flat.update(val)
            else:
                flat[key] = val
        return flat

    def async_show_options_menu(
        self,
        menu_options: list[str] | dict[str, str],
        *,
        step_id: str = "init",
        description_placeholders: dict[str, str] | None = None,
    ) -> config_entries.ConfigFlowResult:
        kw: dict[str, Any] = {"step_id": step_id, "menu_options": menu_options}
        if description_placeholders is not None:
            kw["description_placeholders"] = description_placeholders
        return self.async_show_menu(**kw)

    def async_save_options(
        self, updates: dict[str, Any], *, section_keys: set[str] | None = None
    ) -> config_entries.ConfigFlowResult:
        flat = self.flatten_section_input(updates, section_keys=section_keys)
        entry = self._entry
        existing = dict(entry.options) if entry is not None else {}
        existing.update(flat)
        return self.async_create_entry(title="", data=existing)

    def _opt_num(
        self, key: str, default: float, min_val: float, max_val: float, **kw: Any
    ) -> tuple[Any, Any]:
        as_int = kw.pop("as_int", False)
        val = (
            int(self.get_option(key, default))
            if as_int
            else float(self.get_option(key, default))
        )
        return vol.Optional(key, default=val), _cf_helpers.build_number_selector(
            min_val, max_val, **kw
        )

    def _opt_bool(self, key: str, default: bool = False) -> tuple[Any, Any]:
        val = bool(self.get_option(key, default))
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
        pairs = [
            self._opt_num("request_timeout", default_request_timeout, 1, 120, unit="s"),
            self._opt_num("startup_timeout", default_startup_timeout, 1, 60, unit="s"),
            self._opt_num(
                "max_backoff",
                default_max_backoff,
                30,
                86400,
                step=30,
                unit="s",
                as_int=True,
            ),
        ]
        if include_scan_interval:
            pairs.insert(
                0,
                self.build_scan_interval_field(
                    default=default_scan_interval,
                    min_val=min_scan_interval,
                    max_val=max_scan_interval,
                ),
            )
        return dict(pairs)

    def build_entity_hygiene_schema(
        self, *, include_pruning: bool = False, default_ttl_hours: float = 24.0
    ) -> dict[Any, Any]:
        pairs = [self._opt_bool("keep_empty_attributes", False)]
        if include_pruning:
            pairs.append(self._opt_bool("prune_stale_entities", True))
            pairs.append(
                self._opt_num(
                    "stale_entity_ttl_hours", default_ttl_hours, 0, 720, unit="h"
                )
            )
        return dict(pairs)


__all__ = [
    "BaseConfigFlow",
    "BaseOptionsFlow",
    "NextStep",
    "ProgressFlowMixin",
    *_cf_helpers.__all__,
]
