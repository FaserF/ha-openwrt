"""Runtime-guarded admin LLM API for OpenWrt (HA 2026.11+)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import voluptuous as vol
from homeassistant.const import CONF_HOST
from homeassistant.helpers import llm
from homeassistant.util.hass_dict import HassKey

from .const import DATA_COORDINATOR, DOMAIN

if TYPE_CHECKING:
    from homeassistant.core import CALLBACK_TYPE, HomeAssistant

TOOLS_SUPPORTED = hasattr(llm, "ToolResult") and hasattr(llm, "LLM_API_HOME_ASSISTANT")
DATA_LLM_UNLOAD: HassKey[CALLBACK_TYPE] = HassKey(f"{DOMAIN}_llm_unload")


async def async_setup_llm_api(hass: HomeAssistant) -> CALLBACK_TYPE | None:
    """Register admin-only OpenWrt LLM API once when HA supports it."""
    if not TOOLS_SUPPORTED or DATA_LLM_UNLOAD in hass.data:
        return None

    class _NetworkHealthTool(llm.Tool):
        name = "openwrt_network_health"
        description = (
            "Get status, CPU/RAM load, and client counts for all OpenWrt routers."
        )
        parameters = vol.Schema({})

        async def async_call(
            self,
            hass: HomeAssistant,
            tool_input: llm.ToolInput,
            llm_context: llm.LLMContext,
        ) -> Any:
            entries = {e.entry_id: e for e in hass.config_entries.async_entries(DOMAIN)}
            out = []
            for eid, edata in hass.data.get(DOMAIN, {}).items():
                if not isinstance(edata, dict) or DATA_COORDINATOR not in edata:
                    continue
                coord = edata[DATA_COORDINATOR]
                entry = entries.get(eid)
                out.append(
                    {
                        "host": entry.data.get(CONF_HOST, eid) if entry else eid,
                        "online": bool(getattr(coord, "last_update_success", False)),
                        "clients": len(
                            getattr(
                                getattr(coord, "data", None), "connected_devices", []
                            )
                            or []
                        ),
                    }
                )
            return {"routers": out}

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

    unload = llm.async_register_api(
        hass, _OpenWrtAPI(hass=hass, id=DOMAIN, name="OpenWrt")
    )
    hass.data[DATA_LLM_UNLOAD] = unload
    return unload
