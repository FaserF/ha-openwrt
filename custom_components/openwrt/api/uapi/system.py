# mypy: disable-error-code="attr-defined"
"""System methods for UapiClient."""

from __future__ import annotations

import logging

from ..models import (
    DeviceInfo,
    DiagnosticResult,
    OpenWrtPackages,
    ProcessInfo,
    SystemResources,
)

_LOGGER = logging.getLogger(__name__)


class UapiSystemMixin:
    """System, diagnostics, and package methods for UapiClient."""

    async def get_device_info(self) -> DeviceInfo:
        """Get device information from /system and /uapi/diagnostics."""
        info = DeviceInfo()
        sys_data = await self._request("GET", "/system")
        if isinstance(sys_data, dict):
            info.hostname = str(sys_data.get("hostname") or "")
            info.local_time = str(sys_data.get("timezone") or "")

        diag = await self._request_optional("GET", "/uapi/diagnostics")
        if isinstance(diag, dict):
            info.uptime = int(diag.get("uptime_seconds") or 0)

        # Populate primary LAN MAC if available
        try:
            ifaces = await self.get_network_interfaces()
            for iface in ifaces:
                if iface.name == "lan" and iface.mac_address:
                    info.mac_address = iface.mac_address
                    break
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Failed to resolve MAC from network interfaces: %s", err)

        return info

    async def get_system_resources(self) -> SystemResources:
        """Get system resource usage (uptime from /uapi/diagnostics)."""
        resources = SystemResources()
        diag = await self._request_optional("GET", "/uapi/diagnostics")
        if isinstance(diag, dict):
            resources.uptime = int(diag.get("uptime_seconds") or 0)
        return resources

    async def get_top_processes(self, limit: int = 10) -> list[ProcessInfo]:
        """uapi does not expose OS process lists."""
        return []

    async def check_packages(self) -> OpenWrtPackages:
        """Check installed packages via /packages/installed."""
        pkgs = OpenWrtPackages()
        installed = set(await self.get_installed_packages())
        if not installed:
            return pkgs

        pkgs.sqm_scripts = "sqm-scripts" in installed
        pkgs.mwan3 = "mwan3" in installed
        pkgs.iwinfo = "iwinfo" in installed or "rpcd-mod-iwinfo" in installed
        pkgs.etherwake = "etherwake" in installed
        pkgs.wireguard = "wireguard-tools" in installed or "kmod-wireguard" in installed
        pkgs.openvpn = "openvpn-openssl" in installed or "openvpn-mbedtls" in installed
        pkgs.luci_mod_rpc = "luci-mod-rpc" in installed
        pkgs.adblock = "adblock" in installed
        pkgs.adblock_fast = "adblock-fast" in installed
        pkgs.simple_adblock = "simple-adblock" in installed
        pkgs.ban_ip = "banip" in installed
        pkgs.miniupnpd = "miniupnpd" in installed or "miniupnpd-nftables" in installed
        pkgs.nlbwmon = "nlbwmon" in installed
        pkgs.pbr = "pbr" in installed
        pkgs.adguardhome = "adguardhome" in installed
        pkgs.unbound = "unbound-daemon" in installed
        pkgs.batman_adv = "kmod-batman-adv" in installed
        pkgs.batctl = "batctl-full" in installed or "batctl-default" in installed
        pkgs.snort = "snort3" in installed or "snort" in installed
        pkgs.dhcp = "dnsmasq" in installed or "odhcpd" in installed
        pkgs.wireless = (
            "hostapd" in installed
            or "wpad-basic-mbedtls" in installed
            or "wpad-openssl" in installed
        )
        pkgs.lldp = "lldpd" in installed
        pkgs.tailscale = "tailscale" in installed
        return pkgs

    async def get_installed_packages(self) -> list[str]:
        """Get installed package names from /packages/installed."""
        data = await self._request_optional("GET", "/packages/installed")
        if not isinstance(data, list):
            return []
        result: list[str] = []
        for item in data:
            if isinstance(item, dict):
                name = item.get("name") or item.get("id")
                if name:
                    result.append(str(name))
            elif isinstance(item, str):
                result.append(item)
        return result

    async def perform_diagnostics(
        self, results: list[DiagnosticResult] | None = None
    ) -> list[DiagnosticResult]:
        """Run uapi diagnostics check."""
        results = [] if results is None else results
        health = await self._request_optional("GET", "/healthz")
        if isinstance(health, dict):
            status = health.get("status", "unknown")
            results.append(
                DiagnosticResult(
                    name="uapi_healthz",
                    status="ok" if status == "ok" else "warning",
                    message=f"uapi {health.get('version', '')}: {status}".strip(),
                )
            )
        diag = await self._request_optional("GET", "/uapi/diagnostics")
        if isinstance(diag, dict):
            errors = diag.get("recent_errors") or []
            results.append(
                DiagnosticResult(
                    name="uapi_diagnostics",
                    status="warning" if errors else "ok",
                    message=f"{len(errors)} recent error(s)"
                    if errors
                    else "No recent errors",
                )
            )
        return results

    async def reboot(self) -> bool:
        """uapi does not support system reboot."""
        _LOGGER.warning("Reboot is not supported via the uapi REST API")
        return False

    async def execute_command(self, command: str) -> str:
        """uapi does not support arbitrary shell command execution."""
        _LOGGER.debug(
            "execute_command is not supported via uapi (command_len=%d)",
            len(command),
        )
        return ""

    async def install_firmware(
        self,
        url: str,
        keep_settings: bool = True,
        force: bool = False,
        sha256: str = "",
    ) -> None:
        """uapi does not support sysupgrade firmware flashing."""
        raise NotImplementedError("Firmware installation is not supported via uapi")

    async def download_file(self, remote_path: str, local_path: str) -> bool:
        """uapi does not support arbitrary file downloads."""
        return False

    async def provision_user(
        self,
        username: str,
        password: str,
    ) -> tuple[bool, str | None]:
        """uapi uses bearer tokens; user provisioning is not applicable."""
        return False, "User provisioning is not applicable for uapi bearer tokens."
