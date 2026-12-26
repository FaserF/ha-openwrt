# mypy: disable-error-code="attr-defined"
"""SSH permission and package inspection mixin."""

from __future__ import annotations

import contextlib
import dataclasses
import logging

from ..base import OpenWrtPackages, OpenWrtPermissions

_LOGGER = logging.getLogger(__name__)


class SshClientProbesMixin:
    """Permission and installed-package detection helpers for SshClient."""

    async def check_permissions(self) -> OpenWrtPermissions:
        """Check user permissions via SSH.

        SSH access generally provides full root access, but we try to
        verify if common commands work to be safe.
        """
        perms = OpenWrtPermissions()
        is_root = self.username == "root"

        try:
            # Root always has full permissions
            if is_root:
                perms.read_system = True
                perms.read_network = True
                perms.read_firewall = True
                perms.read_wireless = True
                perms.read_sqm = True
                perms.read_led = True
                perms.read_vpn = True
                perms.read_mwan = True
                perms.read_devices = True
                perms.read_services = True
                perms.write_system = True
                perms.write_network = True
                perms.write_firewall = True
                perms.write_wireless = True
                perms.write_sqm = True
                perms.write_led = True
                perms.write_vpn = True
                perms.write_access_control = True
                perms.write_devices = True
                perms.write_services = True
                perms.read_batman = True
                perms.write_mqtt = True
                return perms

            # 1. Check UCI read access (very common baseline for non-root)
            uci_check = await self._exec("uci show system 2>/dev/null | head -n 1")
            if uci_check.strip():
                perms.read_system = True
                perms.read_network = True
                perms.read_firewall = True
                perms.read_wireless = True
                perms.read_sqm = True
                perms.read_led = True
                perms.read_vpn = True
                perms.read_mwan = True
                perms.read_devices = True
                perms.read_services = True

            # 2. Check UBUS access for critical features
            ubus_list = await self._exec("ubus list 2>/dev/null")
            if "network.wireless" in ubus_list or "iwinfo" in ubus_list:
                perms.read_wireless = True
            elif not perms.read_wireless:
                # If UCI and UBUS both fail for wireless, we might still have iwinfo CLI
                iwinfo_check = await self._exec("iwinfo 2>/dev/null")
                if "ESSID" in iwinfo_check:
                    perms.read_wireless = True

            # 3. Check Batman access
            if "batman-adv" in ubus_list:
                perms.read_batman = True
            elif not perms.read_batman:
                bat_check = await self._exec("[ -d /sys/module/batman_adv ] && echo 1")
                if bat_check.strip() == "1":
                    perms.read_batman = True

            # 4. Write permissions
            # Test write access with a dummy UCI change (without commit)
            try:
                write_check = await self._exec(
                    "uci set system.@system[0].ha_test='1' 2>/dev/null && echo 1"
                )
                if write_check.strip() == "1":
                    perms.write_system = True
                    # Assume others follow if system is writable
                    perms.write_network = True
                    perms.write_firewall = True
                    perms.write_mqtt = True
                    perms.write_wireless = True
                    perms.write_sqm = True
                    perms.write_led = True
                    perms.write_devices = True
                    perms.write_services = True
                    perms.write_access_control = True
                    perms.write_vpn = True

                    # 5. Check for MQTT write access specifically
                    mqtt_check = await self._exec(
                        "[ -w /etc/presence ] || [ -w /tmp ] && echo 1"
                    )
                    if mqtt_check.strip() == "1":
                        perms.write_mqtt = True
            except Exception as err:
                _LOGGER.debug("check_permissions failed: %s", err or type(err).__name__)
        except Exception:
            if is_root:
                # Fallback for root if probes fail
                perms.read_system = True
                perms.read_network = True
                perms.write_system = True
                perms.write_network = True
        return perms

    async def check_packages(self) -> OpenWrtPackages:
        """Check installed packages via SSH probes."""
        packages = OpenWrtPackages()
        try:
            # Step 1: Check existence of binaries or init scripts
            with contextlib.suppress(Exception):
                await self._check_packages_from_files(packages)

            # Step 2: Fallback to full list check
            await self._check_packages_from_opkg(packages)

        except Exception as err:
            _LOGGER.debug("Package check failed via SSH: %s", err)

        self._ensure_all_packages_initialized(packages)
        return packages

    async def _check_packages_from_files(self, packages: OpenWrtPackages) -> None:
        """Identify packages by probing filesystem for binaries or scripts via SSH."""
        cmd = (
            "for f in /etc/init.d/sqm /etc/init.d/mwan3 /usr/bin/iwinfo "
            "/usr/bin/etherwake /usr/bin/wg /usr/sbin/openvpn "
            "/usr/lib/lua/luci/controller/rpc.lua "
            "/usr/share/luci/menu.d/luci-mod-rpc.json "
            "/usr/lib/lua/luci/controller/attendedsysupgrade.lua "
            "/usr/share/luci/menu.d/luci-app-attendedsysupgrade.json "
            "/etc/init.d/adblock /etc/init.d/simple-adblock /etc/init.d/ban-ip /etc/init.d/miniupnpd /etc/init.d/nlbwmon /etc/init.d/pbr /etc/init.d/adguardhome /etc/init.d/unbound /usr/lib/rpcd/led.so /etc/config/sqm /etc/init.d/odhcpd /etc/init.d/lldpd /usr/sbin/batctl /sys/module/batman_adv /usr/bin/stty /bin/stty /usr/bin/timeout /bin/timeout /etc/init.d/snort "
            "/usr/sbin/tailscale /usr/bin/tailscale "
            "/usr/bin/openssl /bin/openssl /usr/bin/base64 /bin/base64; do "
            "if [ -f $f ] || [ -x $f ] || [ -d $f ]; then echo 1; else echo 0; fi; done"
        )
        out = await self._exec(cmd)
        results = out.strip().splitlines()

        def detect(idx: int) -> bool:
            return len(results) > idx and results[idx].strip() == "1"

        packages.sqm_scripts = detect(0) or detect(19)
        packages.mwan3 = detect(1)
        packages.iwinfo = detect(2)
        packages.etherwake = detect(3)
        packages.wireguard = detect(4)
        packages.openvpn = detect(5)
        packages.luci_mod_rpc = detect(6) or detect(7)
        packages.asu = detect(8) or detect(9)
        packages.adblock = detect(10)
        packages.simple_adblock = detect(11)
        packages.ban_ip = detect(12)
        packages.miniupnpd = detect(13)
        packages.nlbwmon = detect(14)
        packages.pbr = detect(15)
        packages.adguardhome = detect(16)
        packages.unbound = detect(17)

        packages.dhcp = detect(20)
        if packages.dhcp:
            # Specifically check for ipv4leases method
            dhcp_check = await self._exec("ubus list dhcp")
            if "ipv4leases" not in dhcp_check:
                packages.dhcp = False
        packages.lldp = detect(21)
        packages.batctl = detect(22)
        packages.batman_adv = detect(23)
        packages.stty = detect(24) or detect(25)
        packages.timeout = detect(26) or detect(27)
        packages.snort = detect(28)
        packages.tailscale = detect(29) or detect(30)
        packages.openssl_util = detect(31) or detect(32)
        packages.coreutils_base64 = detect(33) or detect(34)

        # Detect wireless via presence of iwinfo or ubus network.wireless
        if packages.iwinfo:
            packages.wireless = True
        else:
            # Last ditch check for wireless
            wifi_check = await self._exec("ubus list network.wireless")
            if wifi_check and "network.wireless" in wifi_check:
                packages.wireless = True

    async def _check_packages_from_opkg(self, packages: OpenWrtPackages) -> None:
        """Identify packages by checking the full installed package list."""
        installed = await self.get_installed_packages()
        if not installed:
            return

        mapping = {
            "sqm_scripts": "sqm-scripts",
            "mwan3": "mwan3",
            "iwinfo": "iwinfo",
            "etherwake": "etherwake",
            "wireguard": "wireguard",
            "openvpn": "openvpn",
            "luci_mod_rpc": "luci-rpc",
            "asu": "luci-app-attendedsysupgrade",
            "adblock": "adblock",
            "simple_adblock": "simple-adblock",
            "ban_ip": "ban-ip",
            "dhcp": "odhcpd",
            "lldp": "lldpd",
            "wireless": "iwinfo",
            "batman_adv": "kmod-batman-adv",
            "batctl": "batctl",
            "snort": "snort",
            "tailscale": "tailscale",
            "openssl_util": "openssl-util",
            "coreutils_base64": "coreutils-base64",
        }
        for attr, pkg_name in mapping.items():
            if getattr(packages, attr) is not True:
                if pkg_name in ("wireguard", "openvpn", "batctl"):
                    setattr(packages, attr, any(pkg_name in p for p in installed))
                elif attr == "luci_mod_rpc":
                    setattr(
                        packages,
                        attr,
                        any(p in installed for p in ("luci-rpc", "luci-mod-rpc")),
                    )
                elif attr == "openssl_util":
                    setattr(
                        packages,
                        attr,
                        any(p in installed for p in ("openssl-util", "openssl")),
                    )
                elif attr == "coreutils_base64":
                    setattr(
                        packages,
                        attr,
                        any(p in installed for p in ("coreutils-base64", "base64")),
                    )
                else:
                    setattr(packages, attr, pkg_name in installed)

    def _ensure_all_packages_initialized(self, packages: OpenWrtPackages) -> None:
        """Ensure no package attributes remain as None (default to False)."""
        for field in dataclasses.fields(packages):
            if getattr(packages, field.name) is None:
                setattr(packages, field.name, False)
