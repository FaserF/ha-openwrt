"""Tests for OpenWrt X-Ray frontend, WebSocket API, and guarded LLM API."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from custom_components.openwrt import llm_api, ws_api
from custom_components.openwrt.frontend import (
    dashboard_bundle,
    panel,
    static_files,
)


async def test_static_files_idempotent(hass, tmp_path: Path) -> None:
    """Static path registers once per HA process."""
    hass.data = {}
    hass.async_add_executor_job = AsyncMock(side_effect=lambda fn, *a: fn(*a))
    tmp_path.mkdir(exist_ok=True)
    hass.http = MagicMock()
    hass.http.async_register_static_paths = AsyncMock()
    with patch.object(static_files, "STATIC_PATH", tmp_path):
        await static_files.async_setup_static_files(hass)
        await static_files.async_setup_static_files(hass)
    assert hass.http.async_register_static_paths.await_count == 1


async def test_panel_and_bundle_lifecycle(hass, tmp_path: Path) -> None:
    """Panel and bundle register and clean up cleanly."""
    hass.data = {}
    hass.async_add_executor_job = AsyncMock(side_effect=lambda fn, *a: fn(*a))
    (tmp_path / "panel").mkdir(parents=True)
    (tmp_path / "panel" / panel.PANEL_ENTRY).write_text(
        "console.log(1)", encoding="utf-8"
    )
    (tmp_path / "dashboard").mkdir(parents=True)
    (tmp_path / "dashboard" / "openwrt.js").write_text(
        "console.log(2)", encoding="utf-8"
    )
    with (
        patch.object(static_files, "STATIC_PATH", tmp_path),
        patch.object(panel.panel_custom, "async_register_panel", AsyncMock()) as rp,
        patch.object(panel.frontend, "async_remove_panel") as rmp,
        patch.object(dashboard_bundle, "add_extra_js_url") as ajs,
        patch.object(dashboard_bundle, "remove_extra_js_url") as rjs,
    ):
        up = await panel.async_setup_panel(hass)
        ub = await dashboard_bundle.async_setup_dashboard_bundle(hass)
        assert rp.await_count == 1
        assert rp.await_args.kwargs["config_panel_domain"] == "openwrt"
        assert rp.await_args.kwargs["sidebar_title"] == "OpenWrt"
        assert ajs.call_count == 1
        up()
        ub()
        assert rmp.call_count == 1
        assert rjs.call_count == 1


async def test_llm_api_guarded(hass) -> None:
    """LLM API skips cleanly on older HA."""
    with patch.object(llm_api, "TOOLS_SUPPORTED", False):
        assert await llm_api.async_setup_llm_api(hass) is None


async def test_llm_tool_is_tagged_and_read_only(hass) -> None:
    """Core wants the integration named, MCP clients the read-only flag."""

    # conftest mocks homeassistant, so stand in the llm classes the module uses.
    @dataclass(kw_only=True)
    class FakeAPI:  # a dataclass like llm.API, so class attributes don't count
        hass: object
        id: str
        name: str
        requires_admin: bool = False

    fake_llm = SimpleNamespace(
        Tool=object,
        API=FakeAPI,
        APIInstance=SimpleNamespace,
        ToolAnnotations=SimpleNamespace,
        ToolResult=SimpleNamespace,
        async_register_api=MagicMock(),
    )
    with (
        patch.object(llm_api, "TOOLS_SUPPORTED", True),
        patch.object(llm_api, "llm", fake_llm),
    ):
        release = await llm_api.async_setup_llm_api(hass)
        api = fake_llm.async_register_api.call_args.args[1]
        [tool] = (await api.async_get_api_instance(None)).tools
        result = await tool.async_call(hass, None, None)
        release()
    assert api.requires_admin
    assert tool.integration == "openwrt"
    assert tool.annotations.read_only
    assert not tool.annotations.destructive
    assert result.data == {"routers": []}


async def test_ws_api_idempotent(hass) -> None:
    """WS commands register once."""
    hass.data.pop(ws_api.DATA_WS_REGISTERED, None)
    with patch.object(ws_api.websocket_api, "async_register_command") as reg:
        ws_api.async_setup_ws_api(hass)
        ws_api.async_setup_ws_api(hass)
    assert reg.call_count == 1
