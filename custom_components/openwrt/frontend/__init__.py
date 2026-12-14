"""Frontend bootstrap for OpenWrt (X-Ray panel + dashboard bundle)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from homeassistant.core import callback
from homeassistant.util.hass_dict import HassKey

from ..const import DOMAIN
from .dashboard_bundle import async_setup_dashboard_bundle
from .panel import async_setup_panel
from .static_files import async_setup_static_files

if TYPE_CHECKING:
    from homeassistant.core import CALLBACK_TYPE, HomeAssistant

DATA_FE_REFS: HassKey[int] = HassKey(f"{DOMAIN}_fe_refs")
DATA_FE_UNLOAD: HassKey[CALLBACK_TYPE] = HassKey(f"{DOMAIN}_fe_unload")
DATA_FE_LOCK: HassKey[asyncio.Lock] = HassKey(f"{DOMAIN}_fe_lock")


async def async_setup_frontend(
    hass: HomeAssistant, *, show_in_sidebar: bool = True
) -> CALLBACK_TYPE:
    """Serialize ref-counted frontend setup across multiple OpenWrt router entries."""
    components = getattr(getattr(hass, "config", None), "components", None)
    if not isinstance(components, set):

        @callback
        def _noop_mock() -> None:
            return None

        return _noop_mock

    lock = hass.data.setdefault(DATA_FE_LOCK, asyncio.Lock())
    async with lock:
        await async_setup_static_files(hass)
        if "frontend" not in components:

            @callback
            def _noop() -> None:
                return None

            return _noop

        refs = hass.data.get(DATA_FE_REFS, 0)
        if refs == 0:
            remove_panel = await async_setup_panel(
                hass, show_in_sidebar=show_in_sidebar
            )
            remove_bundle = await async_setup_dashboard_bundle(hass)

            @callback
            def _unload_shared() -> None:
                remove_bundle()
                remove_panel()

            hass.data[DATA_FE_UNLOAD] = _unload_shared

        hass.data[DATA_FE_REFS] = refs + 1

    @callback
    def _async_release() -> None:
        remaining = max(0, hass.data.get(DATA_FE_REFS, 1) - 1)
        hass.data[DATA_FE_REFS] = remaining
        if (
            remaining == 0
            and (unload := hass.data.pop(DATA_FE_UNLOAD, None)) is not None
        ):
            unload()

    return _async_release
