"""WebSocket API for the OpenWrt Network X-Ray panel."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components import websocket_api
from homeassistant.const import CONF_HOST
from homeassistant.core import callback
from homeassistant.util.hass_dict import HassKey

from .const import DATA_COORDINATOR, DOMAIN

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

DATA_WS_REGISTERED: HassKey[bool] = HassKey(f"{DOMAIN}_ws_registered")


@callback
def async_setup_ws_api(hass: HomeAssistant) -> None:
    """Register OpenWrt WebSocket commands once per HA process."""
    if DATA_WS_REGISTERED in hass.data:
        return
    websocket_api.async_register_command(hass, ws_xray_snapshot)
    hass.data[DATA_WS_REGISTERED] = True


@websocket_api.websocket_command({"type": "openwrt/xray_snapshot"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_xray_snapshot(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Aggregate all OpenWrt routers and connected clients for Network X-Ray."""
    routers: list[dict[str, Any]] = []
    clients: list[dict[str, Any]] = []
    entries = {e.entry_id: e for e in hass.config_entries.async_entries(DOMAIN)}
    for entry_id, entry_data in hass.data.get(DOMAIN, {}).items():
        if not isinstance(entry_data, dict):
            continue
        coord = entry_data.get(DATA_COORDINATOR)
        if coord is None:
            continue
        data = getattr(coord, "data", None)
        entry = entries.get(entry_id)
        host = entry.data.get(CONF_HOST, entry_id) if entry else entry_id
        dev_info = getattr(data, "device_info", None)
        sys_res = getattr(data, "system_resources", None)
        conn_devs = list(getattr(data, "connected_devices", []) or [])
        ssid_by_iface = {
            getattr(w, "name", ""): getattr(w, "ssid", "")
            for w in (getattr(data, "wireless_interfaces", []) or [])
            if getattr(w, "name", "")
        }
        routers.append(
            {
                "entry_id": entry_id,
                "host": host,
                "model": getattr(dev_info, "model", "OpenWrt"),
                "firmware": getattr(dev_info, "firmware_version", ""),
                "uptime": getattr(dev_info, "uptime", 0),
                "cpu_load": round(float(getattr(sys_res, "cpu_usage", 0) or 0), 1),
                "mem_pct": round(
                    float(getattr(sys_res, "memory_used_percent", 0) or 0), 1
                ),
                "online": bool(getattr(coord, "last_update_success", False)),
                "client_count": len(conn_devs),
            }
        )
        for dev in conn_devs:
            iface = getattr(dev, "interface", "")
            ssid = ssid_by_iface.get(iface, "") or getattr(dev, "connected_via", "")
            clients.append(
                {
                    "mac": getattr(dev, "mac", ""),
                    "ip": getattr(dev, "ip", ""),
                    "hostname": getattr(dev, "hostname", ""),
                    "ssid": ssid,
                    "signal": getattr(dev, "signal", None),
                    "router_host": host,
                }
            )
    connection.send_result(msg["id"], {"routers": routers, "clients": clients})
