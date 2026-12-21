"""Canonical Home Assistant custom panel loader (re-exported from faserf-ha-templates)."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Final

from faserf_ha_templates.panel_loader import (
    async_register_ha_panel as _async_register_ha_panel,
)
from faserf_ha_templates.panel_loader import (
    async_setup_ha_panel_frontend as _async_setup_ha_panel_frontend,
)

if TYPE_CHECKING:
    from homeassistant.core import CALLBACK_TYPE, HomeAssistant

STATIC_PATH: Final = Path(__file__).resolve().parent.parent / "static"


async def async_register_ha_panel(
    hass: HomeAssistant,
    *,
    domain: str,
    url_path: str,
    title: str,
    icon: str,
    element: str,
    entry: str,
    show_in_sidebar: bool = False,
    require_admin: bool = False,
    docs_url: str | None = None,
) -> CALLBACK_TYPE:
    """Delegate panel registration to centralized faserf-ha-templates."""
    return await _async_register_ha_panel(
        hass,
        domain=domain,
        url_path=url_path,
        title=title,
        icon=icon,
        element=element,
        entry=entry,
        static_path=STATIC_PATH,
        show_in_sidebar=show_in_sidebar,
        require_admin=require_admin,
        docs_url=docs_url,
    )


async def async_setup_ha_panel_frontend(
    hass: HomeAssistant,
    *,
    domain: str,
    url_path: str,
    title: str,
    icon: str,
    element: str,
    entry: str,
    show_in_sidebar: bool = False,
    require_admin: bool = False,
    docs_url: str | None = None,
) -> CALLBACK_TYPE:
    """Delegate ref-counted frontend setup to centralized faserf-ha-templates."""
    return await _async_setup_ha_panel_frontend(
        hass,
        domain=domain,
        url_path=url_path,
        title=title,
        icon=icon,
        element=element,
        entry=entry,
        static_path=STATIC_PATH,
        show_in_sidebar=show_in_sidebar,
        require_admin=require_admin,
        docs_url=docs_url,
    )
