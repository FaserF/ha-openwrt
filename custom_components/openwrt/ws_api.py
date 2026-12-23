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


def _opt_float(
    val: Any, digits: int = 1, *, positive_only: bool = True
) -> float | None:
    if val is None:
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if positive_only and num <= 0:
        return None
    return round(num, digits)


def _opt_int(val: Any, *, positive_only: bool = True) -> int | None:
    if val is None:
        return None
    try:
        num = int(val)
    except (TypeError, ValueError):
        return None
    if positive_only and num <= 0:
        return None
    return num


def _build_firmware(dev_info: Any) -> str | None:
    fw = (getattr(dev_info, "firmware_version", "") or "").strip()
    if fw:
        return fw
    rel_ver = (getattr(dev_info, "release_version", "") or "").strip()
    rel_rev = (getattr(dev_info, "release_revision", "") or "").strip()
    if rel_ver and rel_rev:
        return f"{rel_ver} ({rel_rev})"
    return rel_ver or rel_rev or None


def _build_cpu_load(sys_res: Any) -> float | None:
    cpu_raw = _opt_float(getattr(sys_res, "cpu_usage", None))
    if cpu_raw is not None:
        return cpu_raw
    load_1m = _opt_float(getattr(sys_res, "load_1min", None), 2)
    if load_1m is not None:
        return round(min(100.0, load_1m * 25.0), 1)
    return None


def _build_mem(sys_res: Any) -> tuple[float | None, int | None, int | None, int | None]:
    mem_tot = _opt_int(getattr(sys_res, "memory_total", None))
    mem_used = _opt_int(getattr(sys_res, "memory_used", None), positive_only=False)
    mem_avail = _opt_int(
        getattr(sys_res, "memory_available", None), positive_only=False
    )
    if mem_tot and (mem_used is None or mem_used == 0) and mem_avail is not None:
        mem_used = max(0, mem_tot - mem_avail)
    mem_pct = _opt_float(getattr(sys_res, "memory_used_percent", None))
    if mem_pct is None and mem_tot and mem_used is not None:
        mem_pct = round((mem_used / mem_tot) * 100.0, 1)
    return (
        mem_pct,
        mem_tot,
        mem_used if mem_tot else None,
        mem_avail if mem_tot else None,
    )


def _extract_clients(
    data: Any,
    *,
    entry_id: str,
    host: str,
    ssid_by_iface: dict[str, str],
    band_by_iface: dict[str, str],
) -> list[dict[str, Any]]:
    clients: list[dict[str, Any]] = []
    seen_macs: set[str] = set()

    raw_devs = (
        getattr(data, "all_connected_devices", None)
        or getattr(data, "connected_devices", None)
        or []
    )
    for dev in raw_devs:
        if not getattr(dev, "connected", True):
            continue
        mac = (getattr(dev, "mac", "") or "").lower()
        if mac:
            seen_macs.add(mac)
        iface = getattr(dev, "interface", "") or ""
        is_wireless = bool(getattr(dev, "is_wireless", False))
        ssid = (
            ssid_by_iface.get(iface, "") or getattr(dev, "connected_via", "") or ""
        ).strip()
        band = (
            band_by_iface.get(iface, "") or getattr(dev, "connection_type", "") or ""
        ).strip()
        if not is_wireless and (ssid or ("ghz" in band.lower())):
            is_wireless = True
        raw_sig = _opt_int(getattr(dev, "signal", None), positive_only=False)
        signal = raw_sig if (is_wireless and raw_sig not in (None, 0)) else None
        clients.append(
            {
                "mac": mac,
                "ip": getattr(dev, "ip", "") or "",
                "hostname": getattr(dev, "hostname", "") or "",
                "ssid": ssid,
                "band": band or ("Wi-Fi" if is_wireless else "Wired"),
                "interface": iface,
                "is_wireless": is_wireless,
                "signal": signal,
                "rx_rate": _opt_int(getattr(dev, "rx_rate", None)),
                "tx_rate": _opt_int(getattr(dev, "tx_rate", None)),
                "rx_bytes": _opt_int(getattr(dev, "rx_bytes", None)),
                "tx_bytes": _opt_int(getattr(dev, "tx_bytes", None)),
                "connection_info": getattr(dev, "connection_info", "") or "",
                "router_host": host,
                "entry_id": entry_id,
                "source": "station",
            }
        )

    if not clients:
        for lease in getattr(data, "dhcp_leases", None) or []:
            mac = (getattr(lease, "mac", "") or "").lower()
            if not mac or mac in seen_macs:
                continue
            seen_macs.add(mac)
            clients.append(
                {
                    "mac": mac,
                    "ip": getattr(lease, "ip", "") or "",
                    "hostname": getattr(lease, "hostname", "") or "",
                    "ssid": "",
                    "band": "DHCP",
                    "interface": "",
                    "is_wireless": False,
                    "signal": None,
                    "rx_rate": None,
                    "tx_rate": None,
                    "rx_bytes": None,
                    "tx_bytes": None,
                    "connection_info": "",
                    "router_host": host,
                    "entry_id": entry_id,
                    "source": "lease",
                }
            )
        for nb in getattr(data, "ip_neighbors", None) or []:
            state = (getattr(nb, "state", "") or "").upper()
            if state in {"FAILED", "INCOMPLETE"}:
                continue
            mac = (getattr(nb, "mac", "") or "").lower()
            if not mac or mac in seen_macs:
                continue
            seen_macs.add(mac)
            clients.append(
                {
                    "mac": mac,
                    "ip": getattr(nb, "ip", "") or "",
                    "hostname": "",
                    "ssid": "",
                    "band": state or "ARP",
                    "interface": getattr(nb, "interface", "") or "",
                    "is_wireless": False,
                    "signal": None,
                    "rx_rate": None,
                    "tx_rate": None,
                    "rx_bytes": None,
                    "tx_bytes": None,
                    "connection_info": "",
                    "router_host": host,
                    "entry_id": entry_id,
                    "source": "neighbor",
                }
            )
    return clients


@websocket_api.websocket_command({"type": "openwrt/xray_snapshot"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_xray_snapshot(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Aggregate all OpenWrt routers, clients, Wi-Fi, interfaces, and services."""
    routers: list[dict[str, Any]] = []
    clients: list[dict[str, Any]] = []
    wireless: list[dict[str, Any]] = []
    interfaces: list[dict[str, Any]] = []
    services: list[dict[str, Any]] = []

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
        perms = getattr(data, "permissions", None)

        raw_wifi = getattr(data, "wireless_interfaces", None) or []
        ssid_by_iface = {
            getattr(w, "name", ""): getattr(w, "ssid", "")
            for w in raw_wifi
            if getattr(w, "name", "")
        }
        band_by_iface = {
            getattr(w, "name", ""): getattr(w, "band", "")
            for w in raw_wifi
            if getattr(w, "name", "")
        }

        router_clients = _extract_clients(
            data,
            entry_id=entry_id,
            host=host,
            ssid_by_iface=ssid_by_iface,
            band_by_iface=band_by_iface,
        )
        clients.extend(router_clients)

        for w in raw_wifi:
            wireless.append(
                {
                    "entry_id": entry_id,
                    "router_host": host,
                    "name": getattr(w, "name", "") or "",
                    "ssid": getattr(w, "ssid", "") or "",
                    "band": getattr(w, "band", "") or "",
                    "channel": _opt_int(getattr(w, "channel", None)),
                    "width": getattr(w, "width", "") or "",
                    "encryption": getattr(w, "encryption", "") or "",
                    "clients_count": _opt_int(
                        getattr(w, "clients_count", None), positive_only=False
                    ),
                    "up": bool(getattr(w, "up", False)),
                    "enabled": bool(getattr(w, "enabled", True)),
                    "radio": getattr(w, "radio", "") or "",
                    "radio_enabled": bool(getattr(w, "radio_enabled", True)),
                    "txpower": _opt_int(getattr(w, "txpower", None)),
                    "htmode": getattr(w, "htmode", "") or "",
                    "standard": getattr(w, "standard", "") or "",
                }
            )

        for iface in getattr(data, "network_interfaces", None) or []:
            interfaces.append(
                {
                    "entry_id": entry_id,
                    "router_host": host,
                    "name": getattr(iface, "name", "") or "",
                    "up": bool(getattr(iface, "up", False)),
                    "ipv4": getattr(iface, "ipv4", "")
                    or getattr(iface, "ip_address", "")
                    or "",
                    "ipv6": getattr(iface, "ipv6", "") or "",
                    "rx_bytes": _opt_int(
                        getattr(iface, "rx_bytes", None), positive_only=False
                    ),
                    "tx_bytes": _opt_int(
                        getattr(iface, "tx_bytes", None), positive_only=False
                    ),
                    "rx_rate": _opt_int(
                        getattr(iface, "rx_rate", None), positive_only=False
                    ),
                    "tx_rate": _opt_int(
                        getattr(iface, "tx_rate", None), positive_only=False
                    ),
                }
            )

        for svc in getattr(data, "services", None) or []:
            services.append(
                {
                    "entry_id": entry_id,
                    "router_host": host,
                    "name": getattr(svc, "name", "") or "",
                    "running": bool(getattr(svc, "running", False)),
                    "enabled": bool(getattr(svc, "enabled", False)),
                }
            )

        uptime = _opt_int(getattr(sys_res, "uptime", None)) or _opt_int(
            getattr(dev_info, "uptime", None)
        )
        mem_pct, mem_tot, mem_used, mem_avail = _build_mem(sys_res)
        router_name = (
            getattr(dev_info, "hostname", "") or (entry.title if entry else "") or host
        )
        last_ok = bool(getattr(coord, "last_update_success", False))

        routers.append(
            {
                "entry_id": entry_id,
                "name": router_name,
                "host": f"{router_name} ({host})" if router_name != host else host,
                "raw_host": host,
                "model": getattr(dev_info, "model", "") or None,
                "board_name": getattr(dev_info, "board_name", "") or None,
                "firmware": _build_firmware(dev_info),
                "kernel_version": getattr(dev_info, "kernel_version", "") or None,
                "architecture": getattr(dev_info, "architecture", "") or None,
                "uptime": uptime,
                "cpu_load": _build_cpu_load(sys_res),
                "load_1m": _opt_float(getattr(sys_res, "load_1min", None), 2),
                "load_5m": _opt_float(getattr(sys_res, "load_5min", None), 2),
                "load_15m": _opt_float(getattr(sys_res, "load_15min", None), 2),
                "mem_pct": mem_pct,
                "mem_total": mem_tot,
                "mem_used": mem_used,
                "mem_free": mem_avail,
                "temperature": _opt_float(getattr(sys_res, "temperature", None), 1),
                "conntrack_count": _opt_int(
                    getattr(sys_res, "conntrack_count", None), positive_only=False
                ),
                "conntrack_max": _opt_int(getattr(sys_res, "conntrack_max", None)),
                "online": bool(last_ok or data is not None),
                "last_update_success": last_ok,
                "client_count": len(router_clients),
                "capabilities": {
                    "read_system": bool(getattr(perms, "read_system", False)),
                    "write_system": bool(getattr(perms, "write_system", False)),
                    "read_network": bool(getattr(perms, "read_network", False)),
                    "read_wireless": bool(getattr(perms, "read_wireless", False)),
                    "write_wireless": bool(getattr(perms, "write_wireless", False)),
                    "read_devices": bool(getattr(perms, "read_devices", False)),
                    "read_services": bool(getattr(perms, "read_services", False)),
                    "write_services": bool(getattr(perms, "write_services", False)),
                },
            }
        )

    connection.send_result(
        msg["id"],
        {
            "routers": routers,
            "clients": clients,
            "wireless": wireless,
            "interfaces": interfaces,
            "services": services,
        },
    )
