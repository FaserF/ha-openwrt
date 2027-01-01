"""Runtime-guarded admin LLM API for OpenWrt (HA 2026.11+)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import voluptuous as vol
from homeassistant.const import CONF_HOST
from homeassistant.core import callback
from homeassistant.helpers import llm
from homeassistant.util.hass_dict import HassKey

from .const import DATA_COORDINATOR, DOMAIN

if TYPE_CHECKING:
    from homeassistant.core import CALLBACK_TYPE, HomeAssistant

TOOLS_SUPPORTED = hasattr(llm, "ToolResult") and hasattr(llm, "LLM_API_HOME_ASSISTANT")
DATA_LLM_UNLOAD: HassKey[CALLBACK_TYPE] = HassKey(f"{DOMAIN}_llm_unload")
DATA_LLM_REFS: HassKey[int] = HassKey(f"{DOMAIN}_llm_refs")
DATA_LLM_LOCK: HassKey[asyncio.Lock] = HassKey(f"{DOMAIN}_llm_lock")


async def async_setup_llm_api(hass: HomeAssistant) -> CALLBACK_TYPE | None:
    """Register ref-counted admin-only OpenWrt LLM API when HA supports it."""
    if not TOOLS_SUPPORTED:
        return None

    class _NetworkHealthTool(llm.Tool):
        name = "openwrt_network_health"
        description = (
            "Get status, CPU/RAM load, and client counts for all OpenWrt routers."
        )
        parameters: Any = vol.Schema({})
        integration = DOMAIN
        annotations = llm.ToolAnnotations(
            read_only=True, destructive=False, idempotent=True, open_world=False
        )

        async def async_call(
            self,
            hass: HomeAssistant,
            tool_input: llm.ToolInput,
            llm_context: llm.LLMContext,
        ) -> llm.ToolResult:
            entries = {e.entry_id: e for e in hass.config_entries.async_entries(DOMAIN)}
            out = []
            for eid, edata in hass.data.get(DOMAIN, {}).items():
                if not isinstance(edata, dict) or DATA_COORDINATOR not in edata:
                    continue
                coord = edata[DATA_COORDINATOR]
                data = getattr(coord, "data", None)
                sys_res = getattr(data, "system_resources", None)
                entry = entries.get(eid)
                out.append(
                    {
                        "host": entry.data.get(CONF_HOST, eid) if entry else eid,
                        "online": bool(getattr(coord, "last_update_success", False)),
                        "cpu_usage": round(
                            float(getattr(sys_res, "cpu_usage", 0) or 0), 1
                        ),
                        "memory_used_percent": round(
                            float(getattr(sys_res, "memory_used_percent", 0) or 0), 1
                        ),
                        "clients": len(getattr(data, "connected_devices", []) or []),
                    }
                )
            return llm.ToolResult(data={"routers": out})

    class _OpenWrtAPI(llm.API):
        async def async_get_api_instance(
            self, llm_context: llm.LLMContext
        ) -> llm.APIInstance:
            return llm.APIInstance(
                api=self,
                api_prompt="Admin tools to inspect OpenWrt router health and connected clients.",
                llm_context=llm_context,
                tools=[_NetworkHealthTool()],
            )

    lock = hass.data.setdefault(DATA_LLM_LOCK, asyncio.Lock())
    async with lock:
        refs = hass.data.get(DATA_LLM_REFS, 0)
        if refs == 0:
            # llm.API is a dataclass: a class attribute would not set requires_admin.
            api = _OpenWrtAPI(hass=hass, id=DOMAIN, name="OpenWrt", requires_admin=True)
            hass.data[DATA_LLM_UNLOAD] = llm.async_register_api(hass, api)
        hass.data[DATA_LLM_REFS] = refs + 1

    @callback
    def _async_release() -> None:
        remaining = max(0, hass.data.get(DATA_LLM_REFS, 1) - 1)
        hass.data[DATA_LLM_REFS] = remaining
        if (
            remaining == 0
            and (unload := hass.data.pop(DATA_LLM_UNLOAD, None)) is not None
        ):
            unload()

    return _async_release
