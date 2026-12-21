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
