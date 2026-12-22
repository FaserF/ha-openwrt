"""Tests for the opt-in X-Ray sidebar panel option (#370)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.openwrt.const import (
    CONF_SHOW_IN_SIDEBAR,
    DEFAULT_SHOW_IN_SIDEBAR,
)
from custom_components.openwrt.frontend.panel import async_setup_panel


def test_show_in_sidebar_default_is_opt_in() -> None:
    """Sidebar panel should default to opt-in (False)."""
    assert CONF_SHOW_IN_SIDEBAR == "show_in_sidebar"
    assert DEFAULT_SHOW_IN_SIDEBAR is False


@pytest.mark.asyncio
@pytest.mark.parametrize("show_in_sidebar", [False, True])
async def test_async_setup_panel_respects_show_in_sidebar(
    tmp_path: Path, show_in_sidebar: bool
) -> None:
    """Panel registration passes title/icon only when show_in_sidebar is True."""
    panel_dir = tmp_path / "panel"
    panel_dir.mkdir(parents=True)
    (panel_dir / "openwrt-panel.js").write_text("console.log('ok');", encoding="utf-8")

    hass = MagicMock()
    hass.async_add_executor_job = AsyncMock(side_effect=lambda fn, *args: fn(*args))

    with (
        patch(
            "custom_components.openwrt.frontend.panel.static_files.STATIC_PATH",
            tmp_path,
        ),
        patch(
            "custom_components.openwrt.frontend.panel.panel_custom.async_register_panel",
            new=AsyncMock(),
        ) as mock_register,
    ):
        remove_cb = await async_setup_panel(hass, show_in_sidebar=show_in_sidebar)
        assert callable(remove_cb)

    mock_register.assert_awaited_once()
    kwargs = mock_register.call_args.kwargs
    if show_in_sidebar:
        assert kwargs["sidebar_title"] == "OpenWrt"
        assert kwargs["sidebar_icon"] == "mdi:router-network"
    else:
        assert kwargs["sidebar_title"] is None
        assert kwargs["sidebar_icon"] is None
