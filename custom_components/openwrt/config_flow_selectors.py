# mypy: disable-error-code="attr-defined,unused-ignore,arg-type,return-value,no-redef"
"""HA UI selector, section, deep-link, and connection error helpers for ConfigFlow."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

try:
    from homeassistant.helpers import selector as _ha_selector
except ImportError:
    _ha_selector = None  # type: ignore[assignment]

try:
    from homeassistant.data_entry_flow import section as _ha_section
except ImportError:
    _ha_section = None  # type: ignore[assignment]


def map_connection_error(exc: Exception) -> str:
    """Map common network/auth exceptions to standard HA config_flow error keys."""
    msg = str(exc).lower()
    if any(
        k in msg
        for k in ("401", "403", "unauthorized", "invalid_auth", "authentication")
    ):
        return "invalid_auth"
    if isinstance(exc, (TimeoutError, OSError)) or any(
        k in msg for k in ("timeout", "connect", "unreachable")
    ):
        return "cannot_connect"
    return "unknown"


def build_text_selector(*, multiline: bool = False, text_type: str = "text") -> Any:
    """Return a HA TextSelector (with standalone fallback to str)."""
    if _ha_selector is None or not hasattr(_ha_selector, "TextSelector"):
        return str
    enum = getattr(_ha_selector, "TextSelectorType", None)
    resolved = getattr(enum, text_type.upper(), text_type) if enum else text_type
    return _ha_selector.TextSelector(
        _ha_selector.TextSelectorConfig(multiline=multiline, type=resolved)
    )


def build_password_selector() -> Any:
    """Return a masked HA Password TextSelector."""
    return build_text_selector(text_type="password")


def build_url_selector() -> Any:
    """Return a HA URL TextSelector."""
    return build_text_selector(text_type="url")


def build_boolean_selector() -> Any:
    """Return a HA BooleanSelector (with standalone fallback to bool)."""
    if _ha_selector is None or not hasattr(_ha_selector, "BooleanSelector"):
        return bool
    return _ha_selector.BooleanSelector()


def build_number_selector(
    min_val: float,
    max_val: float,
    *,
    step: float = 1,
    unit: str | None = None,
    mode: str = "box",
) -> Any:
    """Return a HA NumberSelector with optional unit_of_measurement."""
    if _ha_selector is None or not hasattr(_ha_selector, "NumberSelector"):
        return float if isinstance(step, float) and not step.is_integer() else int
    enum = getattr(_ha_selector, "NumberSelectorMode", None)
    cfg: dict[str, Any] = {
        "min": min_val,
        "max": max_val,
        "step": step,
        "mode": getattr(enum, mode.upper(), mode) if enum else mode,
    }
    if unit:
        cfg["unit_of_measurement"] = unit
    return _ha_selector.NumberSelector(_ha_selector.NumberSelectorConfig(**cfg))


def build_select_selector(
    options: list[Any],
    *,
    mode: str = "dropdown",
    multiple: bool = False,
    custom_value: bool = False,
    translation_key: str | None = None,
) -> Any:
    """Return a HA SelectSelector (with standalone fallback)."""
    if _ha_selector is None or not hasattr(_ha_selector, "SelectSelector"):
        return list if multiple else str
    enum = getattr(_ha_selector, "SelectSelectorMode", None)
    cfg: dict[str, Any] = {
        "options": options,
        "mode": getattr(enum, mode.upper(), mode) if enum else mode,
        "multiple": multiple,
        "custom_value": custom_value,
    }
    if translation_key:
        cfg["translation_key"] = translation_key
    return _ha_selector.SelectSelector(_ha_selector.SelectSelectorConfig(**cfg))


def build_section(schema: Any, *, collapsed: bool = True) -> Any:
    """Wrap a vol.Schema in a collapsible HA data_entry_flow.section (safe fallback)."""
    return (
        _ha_section(schema, {"collapsed": collapsed})
        if _ha_section is not None
        else schema
    )


def build_panel_deep_link(
    url_path: str,
    *,
    tab: str = "settings",
    entry_id: str | None = None,
    step_id: str | None = None,
) -> str:
    """Build a canonical deep link into an embedded HA-UI panel section."""
    params: dict[str, str] = {"tab": tab}
    if entry_id:
        params["config_entry"] = entry_id
    if step_id:
        params["step"] = step_id
    return f"/{url_path.strip('/')}?{urlencode(params)}"


def build_runtime_tuning_schema_from(
    opt_num: Any,
    scan_interval_fn: Any,
    *,
    default_scan_interval: int = 300,
    min_scan_interval: int = 30,
    max_scan_interval: int = 86400,
    default_request_timeout: float = 15.0,
    default_startup_timeout: float = 8.0,
    default_max_backoff: int = 300,
    include_scan_interval: bool = True,
) -> dict[Any, Any]:
    """Build standard runtime tuning options schema pairs."""
    pairs = [
        opt_num("request_timeout", default_request_timeout, 1, 120, unit="s"),
        opt_num("startup_timeout", default_startup_timeout, 1, 60, unit="s"),
        opt_num(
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
            scan_interval_fn(
                default=default_scan_interval,
                min_val=min_scan_interval,
                max_val=max_scan_interval,
            ),
        )
    return dict(pairs)


def build_entity_hygiene_schema_from(
    opt_bool: Any,
    opt_num: Any,
    *,
    include_pruning: bool = False,
    default_ttl_hours: float = 24.0,
) -> dict[Any, Any]:
    """Build standard entity hygiene options schema pairs."""
    pairs = [opt_bool("keep_empty_attributes", False)]
    if include_pruning:
        pairs.append(opt_bool("prune_stale_entities", True))
        pairs.append(
            opt_num("stale_entity_ttl_hours", default_ttl_hours, 0, 720, unit="h")
        )
    return dict(pairs)


def build_community_opt_in_schema_from(
    opt_bool: Any, issues_key: str, analytics_key: str
) -> dict[Any, Any]:
    """Return optional HA Sentinel issue-reporting and anonymous analytics toggles."""
    return dict([opt_bool(issues_key, False), opt_bool(analytics_key, False)])


def is_hassio_environment(hass: Any) -> bool:
    """Return True when Home Assistant is running under Supervisor (Hass.io)."""
    if hass is None:
        return False
    try:
        import importlib

        hassio_mod = importlib.import_module("homeassistant.components." + "hassio")
        fn = getattr(hassio_mod, "is_hassio", None)
        return bool(fn(hass)) if callable(fn) else False
    except Exception as err:
        if not isinstance(err, (ImportError, AttributeError)):
            raise
        return False


def discover_companion_entries(
    hass: Any, domain_fields: dict[str, tuple[str, ...]] | None = None
) -> dict[str, dict[str, Any]]:
    """Auto-discover configured companion integrations from hass.config_entries."""
    if hass is None:
        return {}
    targets = domain_fields or {
        "mcphub": ("api_url", "api_key"),
        "paseo": ("url", "api_key"),
        "agy_headless": ("url", "api_key"),
        "omniroute": ("api_url", "api_key"),
        "oidc_provider": ("issuer_url",),
    }
    found: dict[str, dict[str, Any]] = {}
    for domain, fields in targets.items():
        for entry in hass.config_entries.async_entries(domain):
            merged = {**entry.data, **entry.options}
            extracted = {
                f: merged.get(f) for f in fields if merged.get(f) not in (None, "")
            }
            if extracted:
                found[domain] = extracted
                break
    return found


async def async_ensure_application_credentials(
    hass: Any, domain: str, client_id: str, client_secret: str, name: str = ""
) -> bool:
    """Import OAuth2 client credentials into HA Application Credentials when available."""
    if hass is None or not client_id or not client_secret:
        return False
    try:
        import importlib

        mod = importlib.import_module(
            "homeassistant.components." + "application_credentials"
        )
        await mod.async_import_client_credential(
            hass,
            domain,
            mod.ClientCredential(client_id, client_secret, name=name or domain),
        )
        return True
    except Exception as err:
        if not isinstance(err, (ImportError, AttributeError, ValueError)):
            raise
        return False


def build_section_schema_with(
    vol_mod: Any,
    sections: dict[str, tuple[dict[Any, Any], bool]],
    *,
    top_fields: dict[Any, Any] | None = None,
) -> Any:
    """Build a vol.Schema with optional collapsible HA sections."""
    schema_dict: dict[Any, Any] = dict(top_fields or {})
    for sec_key, (fields, collapsed) in sections.items():
        if fields:
            schema_dict[vol_mod.Required(sec_key)] = build_section(
                vol_mod.Schema(fields), collapsed=collapsed
            )
    return vol_mod.Schema(schema_dict)


def flatten_section_input(
    user_input: dict[str, Any], *, section_keys: set[str] | None = None
) -> dict[str, Any]:
    """Flatten nested HA section dicts back into a single options mapping."""
    flat: dict[str, Any] = {}
    for key, val in user_input.items():
        if isinstance(val, dict) and (section_keys is None or key in section_keys):
            flat.update(val)
        else:
            flat[key] = val
    return flat


def build_privacy_fields(
    vol_mod: Any,
    *,
    require_ack: bool,
    show_opt_in: bool,
    privacy_key: str,
    issues_key: str,
    analytics_key: str,
) -> dict[Any, Any]:
    """Build schema fields for the privacy consent and Sentinel opt-in step."""
    sel = build_boolean_selector()
    fields: dict[Any, Any] = {}
    if require_ack:
        fields[vol_mod.Required(privacy_key, default=False)] = sel
    if show_opt_in:
        fields[vol_mod.Optional(issues_key, default=False)] = sel
        fields[vol_mod.Optional(analytics_key, default=False)] = sel
    return fields


def build_search_picker_items(
    options: list[dict[str, str]],
    *,
    is_de: bool,
    allow_retry: bool,
    allow_manual: bool,
) -> list[dict[str, str]]:
    """Append localized retry/manual actions to a search-picker options list."""
    items = list(options)
    if allow_retry:
        items.append(
            {
                "value": "__retry__",
                "label": "🔍 Neue Suche" if is_de else "🔍 Search again",
            }
        )
    if allow_manual:
        items.append(
            {
                "value": "__manual__",
                "label": "✏️ Manuell eingeben" if is_de else "✏️ Enter manually",
            }
        )
    return items


def merge_privacy_opt_in(
    options: dict[str, Any] | None,
    user_input: dict[str, Any],
    show_opt_in: bool,
    issues_key: str,
    analytics_key: str,
) -> dict[str, Any] | None:
    """Merge Sentinel opt-in toggles from user input into entry options."""
    if not show_opt_in:
        return options
    merged = dict(options or {})
    merged[issues_key] = bool(user_input.get(issues_key, False))
    merged[analytics_key] = bool(user_input.get(analytics_key, False))
    return merged


def build_github_api_fields(
    vol_mod: Any, token_key: str, current: str = ""
) -> dict[Any, Any]:
    """Build optional masked GitHub token field for OptionsFlow."""
    return {
        vol_mod.Optional(
            token_key, default=str(current or "")
        ): build_password_selector()
    }


def normalize_github_token_option(
    flat: dict[str, Any], token_key: str = "github_token"
) -> dict[str, Any]:
    """Strip whitespace from optional github_token option if present."""
    if token_key in flat:
        flat[token_key] = str(flat[token_key] or "").strip()
    return flat


def inject_github_api_section(
    vol_mod: Any,
    sections: dict[str, tuple[dict[Any, Any], bool]],
    *,
    current_token: str = "",
    enabled: bool = True,
    token_key: str = "github_token",
) -> dict[str, tuple[dict[Any, Any], bool]]:
    """Append collapsed github_api section unless disabled or already present."""
    merged = dict(sections)
    if enabled and "github_api" not in merged:
        merged["github_api"] = (
            build_github_api_fields(vol_mod, token_key, current_token),
            True,
        )
    return merged


def get_sentinel_github_hint(
    hass: Any, entry: Any = None, lang: str | None = None
) -> str:
    """Resolve active GitHub auth source via HA Sentinel and return localized hint."""
    if lang is None:
        cfg = getattr(getattr(hass, "config", None), "language", "en")
        lang = "de" if str(cfg or "en").lower().startswith("de") else "en"
    has_sentinel = False
    if hass is not None and isinstance(getattr(hass, "data", None), dict):
        prov = hass.data.get("ha_sentinel_github_provider")
        try:
            has_sentinel = (
                prov is not None
                and bool(prov.is_sharing_enabled())
                and bool(prov.is_authenticated())
            )
        except (AttributeError, RuntimeError, TypeError):
            has_sentinel = False
    del entry
    return format_github_auth_hint(has_sentinel, lang)


class FallbackConfigFlow:
    """Minimal ConfigFlow fallback for standalone test environments without HA."""

    def __init_subclass__(cls, **kwargs: Any) -> None:
        pass


class FallbackOptionsFlow:
    """Minimal OptionsFlow fallback for standalone test environments without HA."""

    config_entry: Any = None


class FallbackConfigEntries:
    """Minimal config_entries module fallback when HA is not installed."""

    ConfigFlow = FallbackConfigFlow
    OptionsFlow = FallbackOptionsFlow
    OptionsFlowWithReload = FallbackOptionsFlow
    ConfigFlowResult = dict
    SOURCE_IMPORT = "import"


def load_sibling_module(anchor_file: str | Any, mod_name: str) -> Any:
    """Load a sibling module by filename when imported outside a package."""
    import importlib.util
    import sys
    from pathlib import Path

    p = Path(anchor_file).with_name(f"{mod_name}.py")
    spec = importlib.util.spec_from_file_location(mod_name, p)
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load {p}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


def format_github_auth_hint(sentinel_available: bool, lang: str = "en") -> str:
    """Return localized hint describing active GitHub API auth source."""
    if sentinel_available:
        return (
            "HA Sentinel GitHub-Authentifizierung ist aktiv (5.000 Anfr./h). "
            "Leer lassen, um HA Sentinel zu nutzen, oder eigenen Token zum Überschreiben angeben."
            if lang == "de"
            else "HA Sentinel GitHub authentication is active (5,000 req/h). "
            "Leave empty to use HA Sentinel, or enter a personal token to override."
        )
    return (
        "Optionaler GitHub-API-Token für höhere Limits (5.000 Anfr./h). "
        "Mit installiertem & verbundenem HA Sentinel wird GitHub automatisch genutzt."
        if lang == "de"
        else "Optional GitHub API token for higher rate limits (5,000 req/h). "
        "Connect HA Sentinel to share GitHub auth automatically."
    )
