"""Service registration and handlers for OpenWrt integration."""

from __future__ import annotations

import logging
import os
import shlex
import time
from typing import Any

import voluptuous as vol
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import (
    CONF_BACKUP_RETENTION_DAYS,
    DATA_CLIENT,
    DATA_COORDINATOR,
    DEFAULT_BACKUP_RETENTION_DAYS,
    DOMAIN,
    SERVICE_ADD_STATIC_LEASE,
    SERVICE_BACKUP,
    SERVICE_DELETE_STATIC_LEASE,
    SERVICE_EXEC,
    SERVICE_GENERATE_REPORT,
    SERVICE_GET_RAW_DATA,
    SERVICE_GET_SYSTEM_LOGS,
    SERVICE_INIT,
    SERVICE_REBOOT,
    SERVICE_UCI_GET,
    SERVICE_UCI_SET,
    SERVICE_WOL,
)
from .coordinator import OpenWrtDataCoordinator
from .file_services import register_read_file_service

_LOGGER = logging.getLogger(__name__)


def _cleanup_old_backups(local_dir: str, retention_days: int) -> None:
    """Remove local backup files older than retention_days."""
    now = time.time()
    retention_seconds = retention_days * 86400
    for f in os.listdir(local_dir):
        if f.startswith("backup-ha-") and f.endswith(".tar.gz"):
            f_path = os.path.join(local_dir, f)
            try:
                mtime = os.path.getmtime(f_path)
                if now - mtime > retention_seconds:
                    os.remove(f_path)
                    _LOGGER.info(
                        "Removed old backup file %s due to retention policy (%s days)",
                        f_path,
                        retention_days,
                    )
            except Exception as file_err:
                _LOGGER.warning(
                    "Could not check/remove old backup file %s: %s",
                    f_path,
                    file_err,
                )


def register_services(hass: HomeAssistant) -> None:
    """Register all OpenWrt services."""

    async def _handle_reboot(call: ServiceCall) -> None:
        """Handle reboot service call."""
        entry_id = call.data.get("entry_id")
        failed: list[str] = []
        for eid, data in list(hass.data[DOMAIN].items()):
            # hass.data[DOMAIN] also holds shared stores, not only entries
            if (entry_id and eid != entry_id) or not (
                isinstance(data, dict) and DATA_COORDINATOR in data
            ):
                continue
            coordinator = data[DATA_COORDINATOR]
            try:
                await coordinator.async_reboot()
            except Exception as err:
                # Still reboot the other routers, then report every failure
                _LOGGER.warning("Rebooting %s failed: %s", coordinator.name, err)
                failed.append(f"{coordinator.name}: {err}")
        if failed:
            msg = f"Reboot failed for {'; '.join(failed)}"
            raise HomeAssistantError(msg)

    async def _handle_exec(call: ServiceCall) -> None:
        """Handle execute command service call."""
        entry_id = call.data["entry_id"]
        command = call.data["command"]
        if entry_id in hass.data[DOMAIN]:
            client = hass.data[DOMAIN][entry_id][DATA_CLIENT]
            result = await client.execute_command(command)
            _LOGGER.info("Command result from %s: %s", entry_id, result)

    async def _handle_init(call: ServiceCall) -> None:
        """Handle manage service call."""
        entry_id = call.data["entry_id"]
        service_name = call.data["service_name"]
        action = call.data["action"]
        if "/" in service_name:
            msg = f"Invalid service name {service_name!r}: expected a script name in /etc/init.d"
            raise vol.Invalid(msg)
        if entry_id in hass.data[DOMAIN]:
            client = hass.data[DOMAIN][entry_id][DATA_CLIENT]
            await client.manage_service(service_name, action)

    async def _handle_uci_get(call: ServiceCall) -> ServiceResponse:
        """Handle UCI get service call."""
        entry_id = call.data["entry_id"]
        config = call.data["config"]
        section = call.data.get("section")
        option = call.data.get("option")

        if entry_id not in hass.data[DOMAIN]:
            msg = f"Config entry {entry_id} not found"
            raise vol.Invalid(msg)

        client = hass.data[DOMAIN][entry_id][DATA_CLIENT]

        cmd_parts = ["uci", "get", config]
        if section:
            cmd_parts[-1] += f".{section}"
            if option:
                cmd_parts[-1] += f".{option}"

        cmd = shlex.join(cmd_parts)
        try:
            result = await client.execute_command(cmd)
            return {"value": result.strip() if result else ""}
        except Exception as err:
            msg = f"Failed to get UCI value: {err}"
            raise HomeAssistantError(msg) from err

    async def _handle_uci_set(call: ServiceCall) -> None:
        """Handle UCI set service call."""
        entry_id = call.data["entry_id"]
        config = call.data["config"]
        section = call.data["section"]
        option = call.data.get("option")
        value = call.data["value"]

        if entry_id not in hass.data[DOMAIN]:
            msg = f"Config entry {entry_id} not found"
            raise vol.Invalid(msg)

        client = hass.data[DOMAIN][entry_id][DATA_CLIENT]

        target = f"{config}.{section}"
        if option:
            target += f".{option}"

        cmd = (
            f"uci set {shlex.quote(target)}={shlex.quote(value)} && "
            f"uci commit {shlex.quote(config)} && reload_config"
        )
        try:
            await client.execute_command(cmd)
        except Exception as err:
            msg = f"Failed to set UCI value: {err}"
            raise HomeAssistantError(msg) from err

    async def _handle_wol(call: ServiceCall) -> None:
        """Handle Wake-on-LAN service call."""
        entry_id = call.data["target"]
        mac = call.data.get("mac")
        device_id = call.data.get("device_id")
        entity_id = call.data.get("entity_id")
        interface = call.data.get("interface")

        if entry_id not in hass.data[DOMAIN]:
            msg = f"Config entry {entry_id} not found"
            raise vol.Invalid(msg)

        if not mac:
            if entity_id:
                ent_reg = er.async_get(hass)
                entity = ent_reg.async_get(entity_id)
                if entity and entity.device_id:
                    device_id = entity.device_id

            if device_id:
                dev_reg = dr.async_get(hass)
                device = dev_reg.async_get(device_id)
                if device:
                    for conn in device.connections:
                        if conn[0] == dr.CONNECTION_NETWORK_MAC:
                            mac = conn[1]
                            break
                    if not mac:
                        for ident in device.identifiers:
                            if ident[0] == DOMAIN:
                                potential_mac = ident[1]
                                if len(potential_mac.replace(":", "")) == 12:
                                    mac = potential_mac
                                    break

        if not mac:
            raise HomeAssistantError("Could not resolve a MAC address for Wake-on-LAN")

        client = hass.data[DOMAIN][entry_id][DATA_CLIENT]
        args = ["-i", interface, mac] if interface else [mac]

        try:
            output = await client.execute_command(shlex.join(["ether-wake", *args]))
            if output and "not found" in output.lower():
                await client.execute_command(shlex.join(["etherwake", *args]))
        except Exception as err:
            msg = f"Failed to send WoL packet: {err}"
            raise HomeAssistantError(msg) from err

    hass.services.async_register(
        DOMAIN,
        SERVICE_REBOOT,
        _handle_reboot,
        schema=vol.Schema(
            {
                vol.Optional("entry_id"): cv.string,
            },
        ),
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_EXEC,
        _handle_exec,
        schema=vol.Schema(
            {
                vol.Required("entry_id"): cv.string,
                vol.Required("command"): cv.string,
            },
        ),
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_INIT,
        _handle_init,
        schema=vol.Schema(
            {
                vol.Required("entry_id"): cv.string,
                vol.Required("service_name"): cv.string,
                vol.Required("action"): vol.In(
                    ["start", "stop", "restart", "enable", "disable"],
                ),
            },
        ),
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_WOL,
        _handle_wol,
        schema=vol.Schema(
            {
                vol.Required("target"): cv.string,
                vol.Optional("mac"): cv.string,
                vol.Optional("device_id"): cv.string,
                vol.Optional("entity_id"): cv.string,
                vol.Optional("interface"): cv.string,
            },
        ),
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_UCI_GET,
        _handle_uci_get,
        schema=vol.Schema(
            {
                vol.Required("entry_id"): cv.string,
                vol.Required("config"): cv.string,
                vol.Optional("section"): cv.string,
                vol.Optional("option"): cv.string,
            },
        ),
        supports_response=SupportsResponse.ONLY,
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_UCI_SET,
        _handle_uci_set,
        schema=vol.Schema(
            {
                vol.Required("entry_id"): cv.string,
                vol.Required("config"): cv.string,
                vol.Required("section"): cv.string,
                vol.Optional("option"): cv.string,
                vol.Required("value"): cv.string,
            },
        ),
    )

    async def _handle_backup(call: ServiceCall) -> ServiceResponse:
        """Handle create backup service call."""
        entry_id = call.data["entry_id"]
        custom_path = call.data.get("download_path")

        if entry_id not in hass.data[DOMAIN]:
            msg = f"Config entry {entry_id} not found"
            raise vol.Invalid(msg)

        client = hass.data[DOMAIN][entry_id][DATA_CLIENT]
        try:
            backup_path = await client.create_backup()
            if not backup_path:
                raise HomeAssistantError("Backup creation returned empty path")

            filename = os.path.basename(backup_path)
            if custom_path:
                local_dir = custom_path
                if not os.path.isabs(local_dir):
                    local_dir = hass.config.path(local_dir)
            else:
                local_dir = hass.config.path("openwrt_backups")

            await hass.async_add_executor_job(
                lambda: os.makedirs(local_dir, exist_ok=True)
            )
            local_path = os.path.join(local_dir, filename)

            # Download the backup file from the router
            download_success = await client.download_file(backup_path, local_path)

            # Clean up the remote backup file
            try:
                await client.execute_command(f"rm -f {shlex.quote(backup_path)}")
            except Exception as clean_err:
                _LOGGER.warning(
                    "Could not delete remote backup file %s: %s", backup_path, clean_err
                )

            if not download_success:
                raise HomeAssistantError(
                    "Failed to download the backup file from the router"
                )

            # Perform backup retention cleanup
            try:
                entry = hass.config_entries.async_get_entry(entry_id)
                retention_days = DEFAULT_BACKUP_RETENTION_DAYS
                if entry and entry.options:
                    retention_days = entry.options.get(
                        CONF_BACKUP_RETENTION_DAYS, DEFAULT_BACKUP_RETENTION_DAYS
                    )

                await hass.async_add_executor_job(
                    _cleanup_old_backups, local_dir, retention_days
                )
            except Exception as cleanup_err:
                _LOGGER.warning(
                    "Error performing backup retention cleanup: %s", cleanup_err
                )

            return {
                "backup_path": backup_path,
                "local_path": local_path,
                "filename": filename,
            }
        except Exception as err:
            msg = f"Failed to create backup: {err}"
            raise HomeAssistantError(msg) from err

    hass.services.async_register(
        DOMAIN,
        SERVICE_BACKUP,
        _handle_backup,
        schema=vol.Schema(
            {
                vol.Required("entry_id"): cv.string,
                vol.Optional("download_path"): cv.string,
            },
        ),
        supports_response=SupportsResponse.ONLY,
    )

    async def _handle_generate_report(call: ServiceCall) -> ServiceResponse:
        """Handle generate system report service call."""
        entry_id = call.data["entry_id"]
        if entry_id not in hass.data[DOMAIN]:
            msg = f"Config entry {entry_id} not found"
            raise vol.Invalid(msg)

        coordinator: OpenWrtDataCoordinator = hass.data[DOMAIN][entry_id][
            DATA_COORDINATOR
        ]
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

    async def _handle_add_static_lease(call: ServiceCall) -> None:
        """Handle add static lease service call."""
        entry_id = call.data["entry_id"]
        mac = call.data["mac"]
        ip = call.data["ip"]
        name = call.data.get("name")

        if entry_id not in hass.data[DOMAIN]:
            msg = f"Config entry {entry_id} not found"
            raise vol.Invalid(msg)

        client = hass.data[DOMAIN][entry_id][DATA_CLIENT]

        del_script = f"""m={shlex.quote(mac)}
i=0
while true; do
  val=$(uci get dhcp.@host[$i].mac 2>/dev/null)
  [ -z "$val" ] && break
  if [ "$(echo "$val" | tr 'A-Z' 'a-z')" = "$(echo "$m" | tr 'A-Z' 'a-z')" ]; then
    uci delete dhcp.@host[$i]
    continue
  fi
  i=$((i+1))
done"""

        add_parts = [
            "uci add dhcp host",
            f"uci set dhcp.@host[-1].mac={shlex.quote(mac)}",
            f"uci set dhcp.@host[-1].ip={shlex.quote(ip)}",
        ]
        if name:
            add_parts.append(f"uci set dhcp.@host[-1].name={shlex.quote(name)}")

        add_parts.extend(
            [
                "uci commit dhcp",
                "/etc/init.d/dnsmasq restart || /etc/init.d/odhcpd restart",
            ]
        )

        script = f"{del_script}\n" + "\n".join(add_parts)

        try:
            await client.execute_command(script)
        except Exception as err:
            msg = f"Failed to add static lease: {err}"
            raise HomeAssistantError(msg) from err

    async def _handle_delete_static_lease(call: ServiceCall) -> None:
        """Handle delete static lease service call."""
        entry_id = call.data["entry_id"]
        mac = call.data["mac"]

        if entry_id not in hass.data[DOMAIN]:
            msg = f"Config entry {entry_id} not found"
            raise vol.Invalid(msg)

        client = hass.data[DOMAIN][entry_id][DATA_CLIENT]

        script = f"""m={shlex.quote(mac)}
i=0
while true; do
  val=$(uci get dhcp.@host[$i].mac 2>/dev/null)
  [ -z "$val" ] && break
  if [ "$(echo "$val" | tr 'A-Z' 'a-z')" = "$(echo "$m" | tr 'A-Z' 'a-z')" ]; then
    uci delete dhcp.@host[$i]
    continue
  fi
  i=$((i+1))
done
uci commit dhcp
/etc/init.d/dnsmasq restart || /etc/init.d/odhcpd restart"""

        try:
            await client.execute_command(script)
        except Exception as err:
            msg = f"Failed to delete static lease: {err}"
            raise HomeAssistantError(msg) from err

    hass.services.async_register(
        DOMAIN,
        SERVICE_GENERATE_REPORT,
        _handle_generate_report,
        schema=vol.Schema(
            {
                vol.Required("entry_id"): cv.string,
            },
        ),
        supports_response=SupportsResponse.ONLY,
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_ADD_STATIC_LEASE,
        _handle_add_static_lease,
        schema=vol.Schema(
            {
                vol.Required("entry_id"): cv.string,
                vol.Required("mac"): cv.string,
                vol.Required("ip"): cv.string,
                vol.Optional("name"): cv.string,
            },
        ),
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_DELETE_STATIC_LEASE,
        _handle_delete_static_lease,
        schema=vol.Schema(
            {
                vol.Required("entry_id"): cv.string,
                vol.Required("mac"): cv.string,
            },
        ),
    )

    async def _handle_get_system_logs(call: ServiceCall) -> ServiceResponse:
        """Handle get system/kernel logs service call."""
        entry_id = call.data["entry_id"]
        count = call.data.get("count", 50)
        log_type = call.data.get("log_type", "system")
        log_filter = call.data.get("filter")

        if entry_id not in hass.data[DOMAIN]:
            msg = f"Config entry {entry_id} not found"
            raise vol.Invalid(msg)

        client = hass.data[DOMAIN][entry_id][DATA_CLIENT]
        try:
            if log_filter and not await client.is_valid_log_filter(log_filter):
                msg = f"Invalid filter regular expression: {log_filter}"
                raise ServiceValidationError(msg)
            if log_type == "kernel":
                logs = await client.get_dmesg_logs(count=count, log_filter=log_filter)
            else:
                logs = await client.get_system_logs(count=count, log_filter=log_filter)
            return {"logs": logs}
        except ServiceValidationError:
            raise
        except Exception as err:
            msg = f"Failed to retrieve logs: {err}"
            raise HomeAssistantError(msg) from err

    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_SYSTEM_LOGS,
        _handle_get_system_logs,
        schema=vol.Schema(
            {
                vol.Required("entry_id"): cv.string,
                vol.Optional("count"): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=1000)
                ),
                vol.Optional("log_type"): vol.In(["system", "kernel"]),
                vol.Optional("filter"): cv.string,
            },
        ),
        supports_response=SupportsResponse.ONLY,
    )

    async def _handle_get_raw_data(call: ServiceCall) -> ServiceResponse:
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

    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_RAW_DATA,
        _handle_get_raw_data,
        schema=vol.Schema(
            {
                vol.Optional("entry_id"): cv.string,
            }
        ),
        supports_response=SupportsResponse.ONLY,
    )

    register_read_file_service(hass)
