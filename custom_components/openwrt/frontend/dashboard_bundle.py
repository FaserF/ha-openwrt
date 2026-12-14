"""Auto-load OpenWrt dashboard cards, features, and section strategy."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING, Final

from homeassistant.components.frontend import add_extra_js_url, remove_extra_js_url
from homeassistant.core import callback

from . import static_files

if TYPE_CHECKING:
    from pathlib import Path

    from homeassistant.core import CALLBACK_TYPE, HomeAssistant

BUNDLE_URL: Final = f"{static_files.STATIC_URL}/dashboard/openwrt.js"


def _bundle_file() -> Path:
    return static_files.STATIC_PATH / "dashboard" / "openwrt.js"


def _bundle_url() -> str | None:
    bundle = _bundle_file()
    if not bundle.is_file():
        return None
    digest = hashlib.sha256(bundle.read_bytes()).hexdigest()[:16]
    return f"{BUNDLE_URL}?v={digest}"


async def async_setup_dashboard_bundle(hass: HomeAssistant) -> CALLBACK_TYPE:
    """Register dashboard JS bundle via add_extra_js_url if built."""
    url = await hass.async_add_executor_job(_bundle_url)
    if url is not None:
        add_extra_js_url(hass, url)

    @callback
    def _async_unload() -> None:
        if url is not None:
            remove_extra_js_url(hass, url)

    return _async_unload
