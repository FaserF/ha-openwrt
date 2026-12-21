"""Raw dashboard data and report service handlers for OpenWrt integration."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse

from .const import DATA_COORDINATOR, DOMAIN
from .coordinator import OpenWrtDataCoordinator


async def handle_generate_report(
    hass: HomeAssistant, call: ServiceCall
) -> ServiceResponse:
    """Handle generate system report service call."""
    entry_id = call.data["entry_id"]
    if entry_id not in hass.data[DOMAIN]:
        msg = f"Config entry {entry_id} not found"
        raise vol.Invalid(msg)

    coordinator: OpenWrtDataCoordinator = hass.data[DOMAIN][entry_id][DATA_COORDINATOR]
    data = coordinator.data
    if not data:
        return {"report": "No data available"}

    report = f"# OpenWrt System Report - {data.device_info.hostname}\n\n"
    report += f"**Model:** {data.device_info.model}\n"
    report += f"**Firmware:** {data.device_info.firmware_version}\n"
    report += f"**Uptime:** {data.device_info.uptime}\n\n"

    report += "## System Resources\n"
    report += f"- CPU Load: {data.system_resources.load_1min}, {data.system_resources.load_5min}, {data.system_resources.load_15min}\n"
    report += f"- Memory: {data.system_resources.memory_used} / {data.system_resources.memory_total} MB\n\n"

    report += "## Top Processes\n"
    for p in data.system_resources.top_processes[:10]:
        report += f"- PID {p.pid}: {p.command} ({p.cpu_usage}% CPU, {p.user})\n"

    report += "\n## Recent Logs\n"
    report += "`\n"
    report += "\n".join(data.system_logs[-20:])
    report += "\n`\n"

    return {"report": report}


async def handle_get_raw_data(
    hass: HomeAssistant, call: ServiceCall
) -> ServiceResponse:
    """Return cached router summary and status data for dashboards."""
    entry_id = call.data.get("entry_id")
    entries = hass.data.get(DOMAIN, {})
    if entry_id:
        if entry_id not in entries:
            msg = f"Config entry {entry_id} not found"
            raise vol.Invalid(msg)
        target_id = entry_id
    elif entries:
        target_id = next(iter(entries))
    else:
        return {}

    coordinator: OpenWrtDataCoordinator | None = entries[target_id].get(
        DATA_COORDINATOR
    )
    data = coordinator.data if coordinator else None
    if data is None:
        return {}

    dev = data.device_info
    sys_res = data.system_resources
    connected = [d for d in data.all_connected_devices if d.connected]
    if not connected and data.connected_devices:
        connected = [d for d in data.connected_devices if d.connected]

    ssids = [w.ssid for w in data.wireless_interfaces if w.ssid]
    channels = [
        str(w.channel) for w in data.wireless_interfaces if w.channel is not None
    ]
    wan_iface = next(
        (i for i in data.network_interfaces if i.name.lower().startswith("wan")),
        None,
    )

    # Collect detailed information about connected wireless clients.
    wireless_clients: list[Any] = []

    for device in connected:
        if not device.is_wireless or not device.mac:
            continue

        wifi = next(
            (
                interface
                for interface in data.wireless_interfaces
                if device.interface
                in (
                    interface.name,
                    interface.section,
                    interface.ifname,
                )
            ),
            None,
        )

        wireless_clients.append(
            {
                "mac": device.mac,
                "band": wifi.band if wifi else "",
                "ssid": wifi.ssid if wifi else "",
                "rx_rate": device.rx_rate,
                "tx_rate": device.tx_rate,
                "signal": device.signal,
                "noise": device.noise,
                "interface": device.interface,
                "connected_via": device.connected_via,
                "connection_type": device.connection_type,
            }
        )

    return {
        "device_name": dev.model or dev.hostname or "OpenWrt",
        "hostname": dev.hostname,
        "model": dev.model,
        "firmware_version": dev.release_version,
        "kernel_version": dev.kernel_version,
        "uptime": sys_res.uptime,
        "cpu_load": sys_res.load_1min,
        "memory_usage_pct": (
            round((sys_res.memory_used / sys_res.memory_total) * 100, 1)
            if sys_res.memory_total
            else None
        ),
        "wan_status": "up" if (wan_iface and wan_iface.up) else "unknown",
        "external_ip": data.external_ip
        or (wan_iface.ipv4_address if wan_iface else None),
        "latency_ms": data.latency.latency_ms if data.latency else None,
        "wireless_ssids": ", ".join(dict.fromkeys(ssids)),
        "wireless_channels": ", ".join(dict.fromkeys(channels)),
        "connected_devices_count": len(connected),
        "wireless_clients_count": sum(1 for d in connected if d.is_wireless),
        "wireless_client_macs": [
            device.mac for device in connected if device.is_wireless and device.mac
        ],
        "wireless_clients": wireless_clients,
        "vpn_interfaces_count": len(data.vpn_interfaces),
        "adblock_enabled": bool(data.adblock.enabled) if data.adblock else False,
        "tailscale_running": (
            data.tailscale.backend_state == "Running" if data.tailscale else False
        ),
        "reboot_required": data.reboot_required,
    }
