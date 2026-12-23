# mypy: disable-error-code="attr-defined,unused-ignore,arg-type,return-value,no-redef"
"""Reusable Home Assistant ConfigFlow & OptionsFlow base patterns.

Includes smart threshold progress dialogs, parallel discovery & lookup caching,
dynamic package-scoped external API start screens, auto-mode Privacy onboarding,
and modern BaseOptionsFlow with collapsible sections & categorized menus.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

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
    from . import config_flow_selectors as _cf_selectors
    from .config_flow_progress import ProgressFlowMixin, _finish, _invoke_next_step
    from .ha_sentinel_discovery import (
        CONF_SENTINEL_ANALYTICS_OPT_IN,
        CONF_SENTINEL_ISSUES_OPT_IN,
        is_ha_sentinel_installed,
    )
else:
    import importlib.util as _iu
    import sys as _sys

    def _load_sibling(mod_name: str) -> Any:
        p = Path(__file__).with_name(f"{mod_name}.py")
        spec = _iu.spec_from_file_location(mod_name, p)
        if spec is None or spec.loader is None:
            raise ImportError(f"Could not load {p}")
        mod = _iu.module_from_spec(spec)
        _sys.modules[mod_name] = mod
        spec.loader.exec_module(mod)
        return mod

    _cf_helpers = _load_sibling("config_flow_helpers")
    _cf_selectors = _load_sibling("config_flow_selectors")
    _prog_mod = _load_sibling("config_flow_progress")
    ProgressFlowMixin, _finish, _invoke_next_step = (
        _prog_mod.ProgressFlowMixin,
        _prog_mod._finish,
        _prog_mod._invoke_next_step,
    )
    if Path(__file__).with_name("ha_sentinel_discovery.py").is_file():
        _sd_mod = _load_sibling("ha_sentinel_discovery")
        CONF_SENTINEL_ISSUES_OPT_IN = _sd_mod.CONF_SENTINEL_ISSUES_OPT_IN
        CONF_SENTINEL_ANALYTICS_OPT_IN = _sd_mod.CONF_SENTINEL_ANALYTICS_OPT_IN
        is_ha_sentinel_installed = _sd_mod.is_ha_sentinel_installed
    else:
        CONF_SENTINEL_ISSUES_OPT_IN, CONF_SENTINEL_ANALYTICS_OPT_IN = (
            "sentinel_issues_opt_in",
            "sentinel_analytics_opt_in",
        )
        is_ha_sentinel_installed = lambda hass: False  # noqa: E731

for _sym in _cf_helpers.__all__:
    globals()[_sym] = getattr(_cf_helpers, _sym)

if TYPE_CHECKING:
    from .config_flow_helpers import *  # noqa: F403

_LOGGER = logging.getLogger(__name__)
type NextStep = Callable[[], Any]
if TYPE_CHECKING:
    from homeassistant.config_entries import OptionsFlow as _OPTIONS_FLOW_BASE
else:
    _OPTIONS_FLOW_BASE = getattr(
        config_entries, "OptionsFlowWithReload", config_entries.OptionsFlow
    )


class BaseConfigFlow(ProgressFlowMixin, config_entries.ConfigFlow):
    """Shared ConfigFlow base with dynamic start screen, smart progress, and auto privacy."""

    PRIVACY_MODE: str = "auto"  # "auto" | "required" | "banner_only" | "off"
    PRIVACY_STEP_ENABLED: bool = True
    PRIVACY_REQUIRE_ACKNOWLEDGE: bool = True
    COMMUNITY_OPT_IN_ENABLED: bool = True
    GITHUB_TOKEN_IN_CONFIG_FLOW: bool = False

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
        items = _cf_selectors.build_search_picker_items(
            options,
            is_de=self._flow_language() == "de",
            allow_retry=allow_retry,
            allow_manual=allow_manual,
        )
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

    def _should_require_privacy_ack(self) -> bool:
        mode = str(getattr(self, "PRIVACY_MODE", "auto")).lower()
        if not (
            self.PRIVACY_STEP_ENABLED
            and self.PRIVACY_REQUIRE_ACKNOWLEDGE
            and mode not in ("off", "banner_only")
        ):
            return False
        if mode == "required":
            return True
        iot = str(
            _cf_helpers._read_manifest(self._package_dir()).get("iot_class") or ""
        ).lower()
        return not (iot.startswith("local") or iot == "calculated")

    def _should_prompt_privacy_step(self) -> bool:
        mode = str(getattr(self, "PRIVACY_MODE", "auto")).lower()
        if not self.PRIVACY_STEP_ENABLED or mode in ("off", "banner_only"):
            return False
        ack = self._should_require_privacy_ack()
        return bool(ack or getattr(self, "COMMUNITY_OPT_IN_ENABLED", True))

    def _create_with_optional(
        self, title: str, data: dict[str, Any], options: dict[str, Any] | None
    ) -> config_entries.ConfigFlowResult:
        return self.async_create_entry(
            title=title,
            data=data,
            **({"options": options} if options is not None else {}),
        )

    async def async_finish_with_privacy(
        self,
        title: str,
        data: dict[str, Any],
        *,
        options: dict[str, Any] | None = None,
        inline_accepted: bool | None = None,
        **summary_kw: Any,
    ) -> config_entries.ConfigFlowResult:
        """Create the config entry or route through the unified confirmation & opt-in step."""
        skip_keys = (
            _cf_helpers.CONF_PRIVACY_ACCEPTED,
            CONF_SENTINEL_ISSUES_OPT_IN,
            CONF_SENTINEL_ANALYTICS_OPT_IN,
        )
        clean = {k: v for k, v in data.items() if k not in skip_keys}
        src = (getattr(self, "context", None) or {}).get("source")
        is_import = src == getattr(config_entries, "SOURCE_IMPORT", "import")
        if (
            not self._should_prompt_privacy_step()
            or (
                inline_accepted is True
                and not getattr(self, "COMMUNITY_OPT_IN_ENABLED", True)
            )
            or is_import
        ):
            return self._create_with_optional(title, clean, options)
        self._privacy_pending = {
            "title": title,
            "data": clean,
            "options": dict(options) if options is not None else None,
            **summary_kw,
        }
        return await self.async_step_privacy()

    async def async_step_privacy(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Display transparency summary, privacy notice, and optional HA Sentinel opt-in."""
        pending = getattr(self, "_privacy_pending", None) or {}
        require_ack = self._should_require_privacy_ack()
        show_opt_in = bool(getattr(self, "COMMUNITY_OPT_IN_ENABLED", True))
        errors: dict[str, str] = {}
        if user_input is not None:
            if require_ack and not bool(
                user_input.get(_cf_helpers.CONF_PRIVACY_ACCEPTED, False)
            ):
                errors["base"] = "privacy_required"
            else:
                merged_opts = _cf_selectors.merge_privacy_opt_in(
                    pending.get("options"),
                    user_input,
                    show_opt_in,
                    CONF_SENTINEL_ISSUES_OPT_IN,
                    CONF_SENTINEL_ANALYTICS_OPT_IN,
                )
                return self._create_with_optional(
                    pending.get("title") or "Integration",
                    pending.get("data") or {},
                    merged_opts,
                )
        placeholders = _cf_helpers.build_privacy_summary(
            self._package_dir(),
            pending.get("data") or {},
            extra_hosts=pending.get("extra_hosts"),
            scan_interval_seconds=pending.get("scan_interval_seconds"),
            data_scope=pending.get("data_scope"),
            sentinel_installed=is_ha_sentinel_installed(getattr(self, "hass", None)),
            lang=self._flow_language(),
        )
        fields = _cf_selectors.build_privacy_fields(
            vol,
            require_ack=require_ack,
            show_opt_in=show_opt_in,
            privacy_key=_cf_helpers.CONF_PRIVACY_ACCEPTED,
            issues_key=CONF_SENTINEL_ISSUES_OPT_IN,
            analytics_key=CONF_SENTINEL_ANALYTICS_OPT_IN,
        )
        return self.async_show_form(
            step_id="privacy",
            data_schema=vol.Schema(fields),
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


class BaseOptionsFlow(ProgressFlowMixin, _OPTIONS_FLOW_BASE):  # type: ignore[valid-type,misc]
    """Shared OptionsFlow base with automatic reload, collapsible sections, and menus."""

    GITHUB_API_OPTIONS_ENABLED: bool = True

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

    def build_github_api_schema(self) -> dict[Any, Any]:
        return _cf_selectors.build_github_api_fields(vol, "github_token", str(self.get_option("github_token", "") or ""))

    def get_github_auth_hint(self, lang: str | None = None) -> str:
        return _cf_selectors.get_sentinel_github_hint(getattr(self, "hass", None), self._entry, lang)

    def build_section_schema(
        self,
        sections: dict[str, tuple[dict[Any, Any], bool]],
        *,
        top_fields: dict[Any, Any] | None = None,
        include_github_api: bool | None = None,
    ) -> vol.Schema:
        add_gh = bool(getattr(self, "GITHUB_API_OPTIONS_ENABLED", True)) if include_github_api is None else include_github_api
        merged = _cf_selectors.inject_github_api_section(vol, sections, current_token=str(self.get_option("github_token", "") or ""), enabled=add_gh)
        return _cf_selectors.build_section_schema_with(vol, merged, top_fields=top_fields)

    @staticmethod
    def flatten_section_input(
        user_input: dict[str, Any], *, section_keys: set[str] | None = None
    ) -> dict[str, Any]:
        return _cf_selectors.flatten_section_input(
            user_input, section_keys=section_keys
        )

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
        eff_keys = (set(section_keys) | {"github_api"}) if section_keys is not None else None
        flat = _cf_selectors.normalize_github_token_option(self.flatten_section_input(updates, section_keys=eff_keys))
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
        self, *, default_scan_interval: int = 300, min_scan_interval: int = 30,
        max_scan_interval: int = 86400, default_request_timeout: float = 15.0,
        default_startup_timeout: float = 8.0, default_max_backoff: int = 300,
        include_scan_interval: bool = True,
    ) -> dict[Any, Any]:
        return _cf_selectors.build_runtime_tuning_schema_from(
            self._opt_num, self.build_scan_interval_field,
            default_scan_interval=default_scan_interval, min_scan_interval=min_scan_interval,
            max_scan_interval=max_scan_interval, default_request_timeout=default_request_timeout,
            default_startup_timeout=default_startup_timeout, default_max_backoff=default_max_backoff,
            include_scan_interval=include_scan_interval,
        )

    def build_entity_hygiene_schema(self, *, include_pruning: bool = False, default_ttl_hours: float = 24.0) -> dict[Any, Any]:
        return _cf_selectors.build_entity_hygiene_schema_from(
            self._opt_bool, self._opt_num, include_pruning=include_pruning, default_ttl_hours=default_ttl_hours,
        )

    def build_community_opt_in_schema(self) -> dict[Any, Any]:
        """Return optional HA Sentinel issue-reporting and anonymous analytics toggles."""
        return _cf_selectors.build_community_opt_in_schema_from(
            self._opt_bool, CONF_SENTINEL_ISSUES_OPT_IN, CONF_SENTINEL_ANALYTICS_OPT_IN
        )


__all__ = [
    "BaseConfigFlow",
    "BaseOptionsFlow",
    "NextStep",
    "ProgressFlowMixin",
    *_cf_helpers.__all__,
]
