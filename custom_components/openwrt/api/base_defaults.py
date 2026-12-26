# mypy: disable-error-code="attr-defined"
"""Default UCI, log, backup, and optional feature methods for OpenWrtClient."""

from __future__ import annotations

import json
import logging
import re
import shlex
from datetime import datetime
from typing import Any

from .models import (
    AccessControl,
    AdBlockStatus,
    FirewallRedirect,
    LedInfo,
    MwanPolicy,
    MwanStatus,
    ServiceInfo,
    SimpleAdBlockStatus,
    SqmStatus,
    SystemResources,
    WpsStatus,
)

_LOGGER = logging.getLogger(__name__)


class OpenWrtCommandError(Exception):
    """A command or UCI call on the router failed."""


class OpenWrtClientDefaultsMixin:
    """Default concrete implementations inherited by OpenWrtClient."""

    async def _run_checked(
        self, command: str, params: list[str], *, retry: bool = True
    ) -> str:
        """Run a binary through file_exec and return its stdout, raising if it failed."""
        res = (
            await self.file_exec(command, params)
            if retry
            else await self.file_exec(command, params, retry=False)
        )
        if not res:
            msg = f"{command} cannot be run over this connection"
            raise OpenWrtCommandError(msg)
        if res.get("code", 0) != 0:
            call = shlex.join([command, *params[:3]])
            detail = res.get("stderr") or res.get("stdout")
            msg = f"{call} failed (exit {res['code']}): {detail}"
            raise OpenWrtCommandError(msg)
        return str(res.get("stdout") or "")

    async def _uci_cli(
        self, method: str, params: dict[str, Any], *, retry: bool = True
    ) -> dict[str, Any]:
        """Call the rpcd `uci` object with `ubus call`, the JSON as one argument."""
        out = await self._run_checked(
            "ubus", ["call", "uci", method, json.dumps(params)], retry=retry
        )
        return json.loads(out) if out.strip() else {}

    # UCI primitives. This default runs the ubus CLI on the router (SSH, LuCI shell);
    # UbusClient and LuciRpcClient override them with their native calls.
    # A caller wraps a change as: ops -> uci_commit -> service_reload, and calls
    # uci_revert when anything fails before the commit.

    async def uci_get_all(self, config: str) -> dict[str, dict[str, Any]]:
        """Return every section of a UCI config by id; each holds its ".type"."""
        return (await self._uci_cli("get", {"config": config})).get("values", {})

    async def uci_add(
        self, config: str, section_type: str, values: dict[str, Any]
    ) -> str:
        """Add an anonymous section and return its id."""
        # Never replay anonymous adds after transport errors: a lost reply would duplicate the section.
        result = await self._uci_cli(
            "add",
            {"config": config, "type": section_type, "values": values},
            retry=False,
        )
        return str(result["section"])

    async def uci_set(
        self, config: str, section_id: str, values: dict[str, Any]
    ) -> None:
        """Set options of a section."""
        await self._uci_cli(
            "set", {"config": config, "section": section_id, "values": values}
        )

    async def uci_delete(self, config: str, section_id: str) -> None:
        """Delete a section."""
        await self._uci_cli("delete", {"config": config, "section": section_id})

    async def uci_changes(self, config: str) -> list[Any]:
        """Return the staged, not yet committed changes of a config."""
        return (await self._uci_cli("changes", {"config": config})).get("changes", [])

    async def uci_commit(self, config: str) -> None:
        """Commit the staged changes of a config."""
        await self._uci_cli("commit", {"config": config})

    async def uci_revert(self, config: str) -> None:
        """Discard the staged changes of a config."""
        await self._uci_cli("revert", {"config": config})

    async def service_reload(self, name: str) -> None:
        """Reload an init.d service, raising if the router could not."""
        await self._run_checked(f"/etc/init.d/{name}", ["reload"])

    async def _fetch_conntrack(self, resources: SystemResources) -> None:
        """Populate nf_conntrack count/max from /proc."""
        for attr, path in (
            ("conntrack_count", "/proc/sys/net/netfilter/nf_conntrack_count"),
            ("conntrack_max", "/proc/sys/net/netfilter/nf_conntrack_max"),
        ):
            data = await self.read_file(path)
            if not data:
                continue
            match = re.search(r"\d+", data)
            if match:
                setattr(resources, attr, int(match.group(0)))

    async def kick_device(self, mac_address: str, interface: str) -> bool:
        """Kick a wireless device from the network using hostapd."""
        payload = (
            f'{{"addr":"{mac_address}","reason":5,"deauth":true,"ban_time":60000}}'
        )
        cmd_ubus = shlex.join(
            ["ubus", "call", f"hostapd.{interface}", "del_client", payload]
        )
        try:
            output = await self.execute_command(cmd_ubus)
            if (
                output
                and "Method not found" not in output
                and "Not found" not in output
            ):
                return True
        except Exception as err:
            _LOGGER.debug("kick_device failed: %s", err or type(err).__name__)

        cmd_cli = shlex.join(
            ["hostapd_cli", "-i", interface, "deauthenticate", mac_address]
        )
        try:
            output = await self.execute_command(cmd_cli)
            if output and "OK" in output:
                return True
        except Exception as err:
            _LOGGER.debug("kick_device failed: %s", err or type(err).__name__)

        return False

    async def get_mwan_status(self) -> tuple[list[MwanStatus], list[MwanPolicy]]:
        """Get MWAN3 status and policies (optional, may not be installed)."""
        return [], []

    async def get_wps_status(self) -> WpsStatus:
        """Get WPS status."""
        return WpsStatus()

    async def set_wps(self, enabled: bool) -> bool:
        """Enable or disable WPS."""
        return False

    async def trigger_wps_push(self, interface: str) -> bool:
        """Trigger WPS push button on a specific wireless interface."""
        return False

    async def set_led(self, name: str, brightness: int) -> bool:
        """Set LED brightness (0-255)."""
        return False

    async def get_system_logs(
        self, count: int = 10, log_filter: str | None = None
    ) -> list[str]:
        """Get recent system log entries."""
        return []

    async def is_valid_log_filter(self, log_filter: str) -> bool:
        """Check a log filter with the router's grep, which exits 2 on a bad regex."""
        # BusyBox grep compiles the pattern only once it reads a line, so feed it one
        out = await self.execute_command(
            f"echo | grep -e {shlex.quote(log_filter)} >/dev/null 2>&1; echo $?"
        )
        return out.strip() != "2"

    async def get_dmesg_logs(
        self, count: int = 100, log_filter: str | None = None
    ) -> list[str]:
        """Get recent dmesg kernel log entries."""
        try:
            cmd = "dmesg"
            if log_filter:
                cmd += f" | grep -e {shlex.quote(log_filter)}"
            output = await self.execute_command(f"{cmd} | tail -n {int(count or 100)}")
            if output:
                return [line.strip() for line in output.splitlines() if line.strip()]
        except Exception as err:
            _LOGGER.debug("Failed to retrieve dmesg logs: %s", err)
        return []

    async def get_upgradeable_packages(self) -> dict[str, str]:
        """Get a dictionary of upgradeable packages mapped to their latest versions."""
        try:
            script = (
                "if command -v apk >/dev/null 2>&1; then "
                "  apk list --upgradable 2>/dev/null | awk -F' ' '{print $1}'; "
                "elif command -v opkg >/dev/null 2>&1; then "
                "  opkg list-upgradable 2>/dev/null | awk '{print $1 \" \" $3}'; "
                "fi"
            )
            output = await self.execute_command(script)
            upgrades = {}
            if output:
                for line in output.strip().splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    parts = line.split()
                    if len(parts) == 1:
                        upgrades[parts[0]] = "latest"
                    elif len(parts) >= 2:
                        upgrades[parts[0]] = parts[1]
            return upgrades
        except Exception as err:
            _LOGGER.debug("Failed to check upgradeable packages: %s", err)
            return {}

    async def is_reboot_required(self) -> bool:
        """Check if the system requires a reboot."""
        return False

    async def get_services(self) -> list[ServiceInfo]:
        """Get list of system services."""
        return []

    async def manage_service(self, name: str, action: str) -> bool:
        """Manage a system service (start/stop/restart/enable/disable)."""
        return False

    async def set_wireless_enabled(self, interface: str, enabled: bool) -> bool:
        """Enable or disable a wireless interface."""
        return False

    async def set_radio_enabled(self, radio: str, enabled: bool) -> bool:
        """Physically enable or disable a wireless radio."""
        return await self.set_wireless_enabled(radio, enabled)

    async def set_wireless_network_enabled(
        self,
        interface: str,
        radio: str,
        enabled: bool,
        *,
        disable_radio: bool,
        ssid: str = "",
    ) -> bool:
        """Set an SSID and coordinate its physical radio."""
        if enabled and not await self.set_radio_enabled(radio, True):
            return False
        if not await self.set_wireless_enabled(interface, enabled):
            return False
        if disable_radio:
            return await self.set_radio_enabled(radio, False)
        return True

    async def manage_interface(self, name: str, action: str) -> bool:
        """Manage a network interface (up/down/reconnect)."""
        return False

    async def get_firewall_redirects(self) -> list[FirewallRedirect]:
        """Get firewall port forwarding redirects."""
        return []

    async def set_firewall_redirect_enabled(
        self,
        section_id: str,
        enabled: bool,
    ) -> bool:
        """Enable or disable a firewall redirect."""
        return False

    async def get_access_control(self) -> list[AccessControl]:
        """Get list of access control rules."""
        return []

    async def set_access_control_blocked(self, mac: str, blocked: bool) -> bool:
        """Block or unblock a device's internet access."""
        return False

    async def get_external_ip(self) -> str | None:
        """Get public/external IP address."""
        return None

    async def get_leds(self) -> list[LedInfo]:
        """Get list of router LEDs."""
        return []

    async def get_sqm_status(self) -> list[SqmStatus]:
        """Get SQM status."""
        return []

    async def get_adblock_status(self) -> AdBlockStatus:
        """Get status of the adblock package."""
        return AdBlockStatus()

    async def set_adblock_enabled(self, enabled: bool) -> bool:
        """Enable/disable the adblock service."""
        return False

    async def get_simple_adblock_status(self) -> SimpleAdBlockStatus:
        """Get status of the simple-adblock package."""
        return SimpleAdBlockStatus()

    async def set_simple_adblock_enabled(self, enabled: bool) -> bool:
        """Enable/disable the simple-adblock service."""
        return False

    async def get_adblock_fast_status(self) -> SimpleAdBlockStatus:
        """Get status of the adblock-fast package."""
        return SimpleAdBlockStatus()

    async def set_adblock_fast_enabled(self, enabled: bool) -> bool:
        """Enable/disable the adblock-fast service."""
        return False

    async def set_banip_enabled(self, enabled: bool) -> bool:
        """Enable/disable the banIP service (uci flag + init start/stop)."""
        val = "1" if enabled else "0"
        try:
            await self.execute_command(
                f"uci set banip.global.ban_enabled='{val}' && uci commit banip"
            )
            await self.execute_command(
                f"/etc/init.d/banip {'start' if enabled else 'stop'}"
            )
            return True
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("banip enable/disable failed: %s", err)
            return False

    async def create_backup(self) -> str:
        """Create a configuration backup on the router. Returns the backup file path on the router."""
        try:
            filename = f"backup-ha-{datetime.now().strftime('%Y%m%d-%H%M%S')}.tar.gz"
            path = f"/tmp/{filename}"

            await self.execute_command(f"sysupgrade -b {path}")

            check = await self.execute_command(f"ls {path}")
            if path in check:
                return path
            return ""
        except Exception as err:
            _LOGGER.exception("Backup creation failed: %s", err)
            raise

    @staticmethod
    def _write_bytes(local_path: str, data: bytes) -> None:
        """Write bytes to a file synchronously in a thread."""
        with open(local_path, "wb") as f:
            f.write(data)
