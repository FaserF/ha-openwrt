# mypy: disable-error-code="attr-defined,has-type"
"""LuCI RPC wireless control and section resolution mixin."""

from __future__ import annotations

import json
import logging
import re
import shlex

from .exceptions import LuciRpcError

_LOGGER = logging.getLogger(__name__)


class LuciRpcWirelessControlMixin:
    """Mixin for LuCI RPC wireless control operations."""

    async def _get_wireless_mapping(self) -> tuple[dict[str, str], dict[str, str]]:
        """Get mapping of UCI sections to system names and vice-versa."""
        uci_to_sys: dict[str, str] = {}
        try:
            # Discovery of wireless interfaces via ubus
            wireless_status = await self._rpc_call(
                "sys",
                "exec",
                ["ubus call network.wireless status 2>/dev/null"],
            )
            if wireless_status:
                try:
                    ws_data = json.loads(wireless_status)
                    for radio_data in ws_data.values():
                        if not isinstance(radio_data, dict):
                            continue
                        for iface in radio_data.get("interfaces", []):
                            if "section" in iface and "ifname" in iface:
                                uci_to_sys[iface["section"]] = iface["ifname"]
                except Exception as err:
                    _LOGGER.debug("_get_wireless_mapping failed: %s", err or type(err).__name__)

            # Fallback: Discovery of all hostapd objects via ubus
            if not uci_to_sys:
                try:
                    hostapd_list = await self._rpc_call(
                        "sys",
                        "exec",
                        ["ubus list 'hostapd.*' 2>/dev/null"],
                    )
                    if hostapd_list:
                        for obj in hostapd_list.splitlines():
                            if "." in obj:
                                iface = obj.split(".", 1)[1]
                                # Check if we can find this iface in wireless config via SSID
                                # We'll do this mapping in get_wireless_interfaces
                except Exception as err:
                    _LOGGER.debug("_get_wireless_mapping failed: %s", err or type(err).__name__)
        except LuciRpcError as err:
            _LOGGER.debug("_get_wireless_mapping failed: %s", err or type(err).__name__)

        sys_to_uci = {v: k for k, v in uci_to_sys.items()}
        self._uci_to_sys = uci_to_sys
        self._sys_to_uci = sys_to_uci
        return uci_to_sys, sys_to_uci

    async def _resolve_wireless_section_luci(
        self, interface: str, radio: str = "", ssid: str = ""
    ) -> str:
        """Resolve interface or kernel name to a valid UCI section."""
        try:
            uci_str = await self.execute_command("uci show wireless 2>/dev/null")
            if uci_str:
                sections = set()
                wifi_ifaces = []
                for line in uci_str.splitlines():
                    if "=wifi-iface" in line:
                        sect = line.split("=")[0].split(".")[-1].strip()
                        sections.add(sect)
                        wifi_ifaces.append(sect)
                if interface in sections:
                    return interface
                match = re.match(r"^wifinet(\d+)$", interface, re.IGNORECASE)
                if match:
                    idx = int(match.group(1))
                    if 0 <= idx < len(wifi_ifaces):
                        return wifi_ifaces[idx]
                    return f"@wifi-iface[{idx}]"
        except Exception as err:
            _LOGGER.debug("Failed to resolve wireless UCI section via LuCI: %s", err)

        match = re.match(r"^wifinet(\d+)$", interface, re.IGNORECASE)
        return f"@wifi-iface[{match.group(1)}]" if match else interface

    async def _exec_wireless_mutation(self, commands: list[str]) -> None:
        """Execute wireless commands and raise when the router reports a failure."""
        # sys.exec directly: execute_command turns a refused call into "", losing
        # the reason, and its file.exec fallback has no LuCI RPC endpoint.
        script = f"{{ {' && '.join(commands)}; }} 2>&1; echo __HA_RC__$?"
        output = await self._rpc_call("sys", "exec", [script]) or ""
        body, marker, code = output.rpartition("__HA_RC__")
        if not marker or code.strip() != "0":
            raise LuciRpcError((body if marker else output).strip() or "no output")

    async def set_wireless_enabled(self, interface: str, enabled: bool) -> bool:
        """Enable or disable a wireless radio via UCI."""
        try:
            target = await self._resolve_wireless_section_luci(interface)
            action = "0" if enabled else "1"
            await self._exec_wireless_mutation(
                [
                    f"uci set {shlex.quote(f'wireless.{target}.disabled={action}')}",
                    "uci commit wireless",
                    "wifi reload",
                ]
            )
            self._invalidate_slow_poll()
            return True
        except Exception as err:
            _LOGGER.error("Failed to change wireless state of %s: %s", interface, err)
            return False

    async def set_wireless_network_enabled(
        self,
        interface: str,
        radio: str,
        enabled: bool,
        *,
        disable_radio: bool,
        ssid: str = "",
    ) -> bool:
        """Set an SSID and its radio in one UCI transaction."""
        try:
            target = await self._resolve_wireless_section_luci(
                interface, radio=radio, ssid=ssid
            )
            assignments = []
            if enabled:
                assignments.append(f"wireless.{radio}.disabled=0")
            assignments.append(f"wireless.{target}.disabled={0 if enabled else 1}")
            if disable_radio:
                assignments.append(f"wireless.{radio}.disabled=1")
            commands = [f"uci set {shlex.quote(value)}" for value in assignments]
            commands.extend(("uci commit wireless", "wifi reload"))
            await self._exec_wireless_mutation(commands)
            self._invalidate_slow_poll()
            return True
        except Exception as err:
            _LOGGER.error("Failed to change wireless state of %s: %s", interface, err)
            return False

    async def trigger_wps_push(self, interface: str) -> bool:
        """Trigger WPS push button via LuCI RPC."""
        try:
            # Try wps_start first (standard OpenWrt hostapd method), fallback to wps_push
            try:
                await self.execute_command(
                    f"ubus call {shlex.quote(f'hostapd.{interface}')} wps_start"
                )
                return True
            except Exception:
                await self.execute_command(
                    f"ubus call {shlex.quote(f'hostapd.{interface}')} wps_push"
                )
                return True
        except Exception as err:
            _LOGGER.debug(
                "Failed to trigger WPS push via luci_rpc for %s: %s", interface, err
            )
            return False
