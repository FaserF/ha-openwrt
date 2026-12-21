"""Embedded Network X-Ray sidebar panel for OpenWrt."""

from __future__ import annotations

import hashlib
import inspect
from typing import TYPE_CHECKING, Any, Final

from homeassistant.components import frontend, panel_custom
from homeassistant.core import callback

from . import static_files

if TYPE_CHECKING:
    from homeassistant.core import CALLBACK_TYPE, HomeAssistant

DOMAIN: Final = "openwrt"
PANEL_URL_PATH: Final = "openwrt-xray"
PANEL_TITLE: Final = "OpenWrt X-Ray"
PANEL_ICON: Final = "mdi:router-network"
PANEL_ELEMENT: Final = "openwrt-xray-panel"
PANEL_ENTRY: Final = "openwrt-panel.js"


def _panel_cache_key() -> str | None:
    entry = static_files.STATIC_PATH / "panel" / PANEL_ENTRY
    if not entry.is_file():
        return None
    return hashlib.sha256(entry.read_bytes()).hexdigest()[:16]


async def async_setup_panel(
    hass: HomeAssistant, *, show_in_sidebar: bool = True
) -> CALLBACK_TYPE:
    """Register embedded OpenWrt X-Ray panel (HA 2026.12+ native)."""
    cache_key = await hass.async_add_executor_job(_panel_cache_key)
    if cache_key is None:

        @callback
        def _noop() -> None:
            return None

        return _noop

    module_url = f"{static_files.STATIC_URL}/panel/{PANEL_ENTRY}?v={cache_key}"
    kwargs: dict[str, Any] = {
        "webcomponent_name": PANEL_ELEMENT,
        "frontend_url_path": PANEL_URL_PATH,
        "sidebar_title": PANEL_TITLE if show_in_sidebar else None,
        "sidebar_icon": PANEL_ICON if show_in_sidebar else None,
        "module_url": module_url,
        "embed_iframe": False,
        "require_admin": True,
        "config_panel_domain": DOMAIN,
        "handle_safe_area": True,
    }
    try:
        sig = inspect.signature(panel_custom.async_register_panel)
        if not any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
        ):
            kwargs = {k: v for k, v in kwargs.items() if k in sig.parameters}
    except TypeError, ValueError:
        pass

    await panel_custom.async_register_panel(hass, **kwargs)

    @callback
    def _async_remove() -> None:
        frontend.async_remove_panel(hass, PANEL_URL_PATH, warn_if_unknown=False)

    return _async_remove
