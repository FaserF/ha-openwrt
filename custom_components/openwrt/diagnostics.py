"""Diagnostics support for OpenWrt integration."""

from __future__ import annotations

import math
import re
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import (
    CONF_MQTT_PRESENCE,
    DATA_CLIENT,
    DATA_COORDINATOR,
    DATA_PUSH_MANAGER,
    DOMAIN,
    SECRET_KEYS,
)
from .coordinator import OpenWrtDataCoordinator

TO_REDACT = {
    *SECRET_KEYS,
    "external_ip",
    "ipv4_address",
    "ipv6_address",
    "host",
    "mqtt_broker",
    "mac",
    "mac_address",
    "public_key",
    "private_key",
    "token",
    "secret",
    "api_key",
    "authorization",
    "cookie",
    "endpoint",
    "allowed_ips",
}
ISSUE_KEYS_TO_REDACT = {"host", "username", "entry_title"}


def _known_hostnames(data: Any) -> re.Pattern[str] | None:
    """Match the DHCP lease and client hostnames the integration knows of."""
    names = {
        name
        for name in (
            *(lease.hostname for lease in data.dhcp_leases),
            *(device.hostname for device in data.all_connected_devices),
        )
        if name and name != "*"
    }
    if not names:
        return None
    words = "|".join(map(re.escape, sorted(names, key=len, reverse=True)))
    return re.compile(rf"(?<![\w-])(?:{words})(?![\w-])", re.IGNORECASE)


def redact_log_line(line: str, hostnames: re.Pattern[str] | None = None) -> str:
    """Redact IPs, MACs, credentials, tokens, emails, domains and known hostnames."""
    line = re.sub(r"(?:[0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}", "[REDACTED_MAC]", line)
    line = re.sub(
        r"\b(?:[a-zA-Z][a-zA-Z0-9+.-]*://)[^:@/\s]+:[^@/\s]+@",
        "https://[REDACTED_CRED]@",
        line,
    )
    line = re.sub(
        r"(\b(?:Bearer|Basic|Token)\s+)[A-Za-z0-9._~+/=-]{8,}",
        r"\1[REDACTED_TOKEN]",
        line,
        flags=re.IGNORECASE,
    )
    line = re.sub(
        r"((?:password|passwd|secret|token|api[_-]?key|cookie)\s*[:=]\s*['\"]?)([^\s'\",;}\]]+)",
        r"\1[REDACTED_SECRET]",
        line,
        flags=re.IGNORECASE,
    )
    line = re.sub(
        r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b", "[REDACTED_EMAIL]", line
    )
    line = re.sub(
        r"\b[a-zA-Z0-9._-]+\.(?:tailnet\.[a-zA-Z0-9.-]+|ts\.net|local|lan|home\.arpa|internal)\b",
        "[REDACTED_HOST]",
        line,
        flags=re.IGNORECASE,
    )
    line = re.sub(
        r"(?<![vV\d.])\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b(?![\d.])",
        "[REDACTED_IP]",
        line,
    )
    line = re.sub(
        r"(?<![:\w])(?:[0-9a-fA-F]{1,4}:){3,7}[0-9a-fA-F]{1,4}(?![:\w])|(?<![:\w])(?:[0-9a-fA-F]{1,4}:){1,6}:[0-9a-fA-F:]{1,20}(?![:\w])",
        "[REDACTED_IP]",
        line,
    )
    # Last, so a short hostname cannot split a MAC or IP before those are redacted
    if hostnames:
        line = hostnames.sub("[REDACTED_HOST]", line)
    return line


def _to_json_safe(obj: Any) -> Any:
    """Convert to JSON safe."""
    if isinstance(obj, bool) or obj is None:
        return obj
    if isinstance(obj, (int, str)):
        return obj
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return str(obj)
        return obj
    if isinstance(obj, (list, tuple, set)):
        return [_to_json_safe(i) for i in obj]
    if isinstance(obj, dict):
        return {str(k): _to_json_safe(v) for k, v in obj.items()}
    if hasattr(obj, "__dict__"):
        return _to_json_safe(obj.__dict__)
    return str(obj)


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: ConfigEntry,
) -> dict[str, Any]:
    """Return diagnostics."""
    try:
        coordinator: OpenWrtDataCoordinator = hass.data[DOMAIN][entry.entry_id][
            DATA_COORDINATOR
        ]
        data = coordinator.data
    except (KeyError, AttributeError):
        return {"error": "Coordinator not found"}

    diag: dict[str, Any] = {
        "config_entry": async_redact_data(dict(entry.data), TO_REDACT),
        "options": async_redact_data(dict(entry.options), TO_REDACT),
        "coordinator_last_update_success": coordinator.last_update_success,
    }

    if push_manager := hass.data[DOMAIN][entry.entry_id].get(DATA_PUSH_MANAGER):
        diag["push_receivers"] = push_manager.diagnostics()

    if data:
        try:
            diag["device_info"] = {
                "hostname": data.device_info.hostname,
                "model": data.device_info.model,
                "board_name": data.device_info.board_name,
                "firmware_version": data.device_info.firmware_version,
                "kernel_version": data.device_info.kernel_version,
                "architecture": data.device_info.architecture,
                "target": data.device_info.target,
                "release_distribution": data.device_info.release_distribution,
                "release_version": data.device_info.release_version,
                "release_revision": data.device_info.release_revision,
                "mac_address": "[REDACTED_MAC]"
                if data.device_info.mac_address
                else None,
                "uptime": data.device_info.uptime,
            }
            diag["system_resources"] = {
                "memory_total": data.system_resources.memory_total,
                "memory_used": data.system_resources.memory_used,
                "memory_free": data.system_resources.memory_free,
                "load_1min": data.system_resources.load_1min,
                "load_5min": data.system_resources.load_5min,
                "load_15min": data.system_resources.load_15min,
                "uptime": data.system_resources.uptime,
                "temperature": data.system_resources.temperature,
                "filesystem_total": data.system_resources.filesystem_total,
                "filesystem_used": data.system_resources.filesystem_used,
            }
            diag["connected_devices_count"] = sum(
                1 for d in data.all_connected_devices if d.connected
            )
            diag["wireless_clients_count"] = (
                wl_cnt
                if (
                    (
                        wl_cnt := sum(
                            1
                            for d in data.all_connected_devices
                            if d.is_wireless and d.connected
                        )
                    )
                    > 0
                    or any(d.is_wireless for d in data.all_connected_devices)
                )
                else sum(
                    w.clients_count
                    for w in data.wireless_interfaces
                    if w.clients_count is not None
                )
            )
            diag["firmware"] = {
                "upgradable": data.firmware_upgradable,
                "current_version": data.firmware_current_version,
                "latest_version": data.firmware_latest_version,
                "is_custom_build": data.is_custom_build,
            }
            diag["connected_devices_sample"] = [
                {
                    "mac": d.mac,
                    "is_wireless": d.is_wireless,
                    "connected": d.connected,
                    "neighbor_state": d.neighbor_state,
                    "fdb_age": d.fdb_age,
                    "port": d.port,
                    "interface": d.interface,
                }
                for d in data.all_connected_devices
                if d.connected
            ][:20]
            diag["wireless_interfaces"] = [
                {
                    "name": w.name,
                    "ssid": w.ssid,
                    "mode": w.mode,
                    "channel": w.channel,
                    "frequency": w.frequency,
                    "signal": w.signal,
                    "noise": w.noise,
                    "enabled": w.enabled,
                    "up": w.up,
                    "clients_count": w.clients_count,
                }
                for w in data.wireless_interfaces
            ]
            diag["mwan_status"] = [
                {
                    "interface": m.interface_name,
                    "status": m.status,
                    "online_ratio": m.online_ratio,
                }
                for m in data.mwan_status
            ]
            diag["packages"] = {
                "sqm_scripts": data.packages.sqm_scripts,
                "mwan3": data.packages.mwan3,
                "iwinfo": data.packages.iwinfo,
                "etherwake": data.packages.etherwake,
                "wireguard": data.packages.wireguard,
                "openvpn": data.packages.openvpn,
                "luci_mod_rpc": data.packages.luci_mod_rpc,
                "asu": data.packages.asu,
                "adblock": data.packages.adblock,
                "simple_adblock": data.packages.simple_adblock,
                "ban_ip": data.packages.ban_ip,
                "tailscale": data.packages.tailscale,
            }
            if data.tailscale is not None:
                # Counts and states only: no IPs, hostnames or tailnet names.
                diag["tailscale"] = {
                    "backend_state": data.tailscale.backend_state,
                    "version": data.tailscale.version,
                    "daemon_running": data.tailscale.daemon_running,
                    "needs_login": data.tailscale.needs_login,
                    "peers_total": len(data.tailscale.peers),
                    "peers_online": sum(1 for p in data.tailscale.peers if p.online),
                    "health_count": len(data.tailscale.health),
                    "exit_node_in_use": data.tailscale.exit_node_in_use,
                }
            diag["top_processes"] = [
                {
                    "pid": p.pid,
                    "user": p.user,
                    "cpu": p.cpu_usage,
                    "command": redact_log_line(str(p.command or "")),
                }
                for p in data.system_resources.top_processes[:5]
            ]

            # Fetch more lines than the coordinator polls, to help bug reports
            client = hass.data[DOMAIN][entry.entry_id].get(DATA_CLIENT)
            system_logs = (
                await client.get_system_logs(count=100) if client else []
            ) or getattr(data, "system_logs", [])
            hostnames = _known_hostnames(data)
            diag["system_logs"] = [
                redact_log_line(line, hostnames) for line in system_logs
            ]
            diag["dmesg_logs"] = [
                redact_log_line(line, hostnames)
                for line in getattr(data, "dmesg_logs", [])
            ]

            if entry.options.get(CONF_MQTT_PRESENCE, False):
                logs = data.mqtt_presence_logs or []
                diag["mqtt_presence"] = {
                    "status": data.mqtt_presence_status,
                    "logs_summary": {
                        "count": len(logs),
                        "last_log_timestamp": (
                            logs[-1].split(" - ")[0]
                            if logs and " - " in logs[-1]
                            else None
                        ),
                        "logs": "[REDACTED]",
                    },
                }
        except Exception as err:
            diag["data_error"] = str(err)

    # Registry debug: safe serialization (all primitives)
    reg_devices = []
    reg_entities = []

    try:
        dev_reg = dr.async_get(hass)
        ent_reg = er.async_get(hass)

        for _dev in dr.async_entries_for_config_entry(dev_reg, entry.entry_id):
            reg_devices.append(
                {
                    "id": str(_dev.id),
                    "name": str(_dev.name or ""),
                    "model": str(_dev.model or ""),
                    "manufacturer": str(_dev.manufacturer or ""),
                    "sw_version": str(_dev.sw_version or ""),
                    "via_device_id": str(_dev.via_device_id or ""),
                    "config_entries": (
                        [getattr(_dev, "config_entry_id", None)]
                        if getattr(_dev, "config_entry_id", None)
                        else [entry.entry_id]
                    ),
                    "identifiers": [
                        [redact_log_line(str(x)) for x in i] for i in _dev.identifiers
                    ],
                    "connections": [
                        [redact_log_line(str(x)) for x in c] for c in _dev.connections
                    ],
                }
            )

        for _ent in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
            reg_entities.append(
                {
                    "entity_id": str(_ent.entity_id),
                    "unique_id": str(_ent.unique_id),
                    "domain": str(_ent.domain),
                    "disabled": _ent.disabled_by is not None,
                    "device_id": str(_ent.device_id),
                    "original_name": str(_ent.original_name or ""),
                }
            )
    except Exception as err:
        diag["registry_debug_error"] = str(err)

    diag["registry_debug"] = {
        "devices": reg_devices,
        "entities": reg_entities,
        "config_entry_unique_id": entry.unique_id,
        "config_entry_id": entry.entry_id,
    }

    # Ensure all data is JSON safe to prevent corruption/download failures
    return _to_json_safe(diag)
