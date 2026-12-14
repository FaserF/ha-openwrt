"""Serve built OpenWrt frontend assets."""

from __future__ import annotations

from pathlib import Path
from typing import Final

from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant
from homeassistant.util.hass_dict import HassKey

from ..const import DOMAIN

STATIC_PATH: Final = Path(__file__).resolve().parent.parent / "static"
STATIC_URL: Final = f"/api/{DOMAIN}/static"
DATA_STATIC_SERVED: HassKey[bool] = HassKey(f"{DOMAIN}_static_files_served")


async def async_setup_static_files(hass: HomeAssistant) -> None:
    """Register static path once per HA process if built assets exist."""
    if hass.http is None or DATA_STATIC_SERVED in hass.data:
        return
    if not await hass.async_add_executor_job(STATIC_PATH.is_dir):
        return
    await hass.http.async_register_static_paths(
        [StaticPathConfig(STATIC_URL, str(STATIC_PATH), cache_headers=True)]
    )
    hass.data[DATA_STATIC_SERVED] = True
