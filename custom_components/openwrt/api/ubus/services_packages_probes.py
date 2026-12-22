# mypy: disable-error-code="attr-defined,has-type"
"""Ubus package fallback probing mixin."""

from __future__ import annotations

import contextlib
import dataclasses

from ..base import OpenWrtPackages


class UbusPackageProbesMixin:
    """Fallback package detection helpers for UbusClient."""

    def _check_packages_from_ubus(
        self, packages: OpenWrtPackages, objects: list[str]
    ) -> None:
        """Identify packages based on existence of specific ubus objects."""
        packages.luci_mod_rpc = "luci" in objects
        packages.iwinfo = "iwinfo" in objects
        packages.mwan3 = "mwan3" in objects or "mwan3.status" in objects
        packages.sqm_scripts = "sqm" in objects
        packages.wireguard = "wg" in objects
        packages.asu = "attendedsysupgrade" in objects

    async def _check_packages_from_uci(
        self, packages: OpenWrtPackages, objects: list[str]
    ) -> None:
        """Identify packages based on existence of specific UCI configs."""
        configs = [
            ("sqm", "sqm_scripts"),
            ("mwan3", "mwan3"),
            ("openvpn", "openvpn"),
            ("attendedsysupgrade", "asu"),
            ("tailscale", "tailscale"),
        ]
        for config, attr in configs:
            if getattr(packages, attr) is not True:
                with contextlib.suppress(Exception):
                    await self._call("uci", "get", {"config": config})
                    setattr(packages, attr, True)

        if packages.wireguard is not True:
            with contextlib.suppress(Exception):
                res = await self._call("uci", "get", {"config": "network"})
                if (
                    res
                    and isinstance(res, dict)
                    and any(
                        v.get("proto") == "wireguard"
                        for v in res.values()
                        if isinstance(v, dict)
                    )
                ):
                    packages.wireguard = True

    async def _check_packages_from_files(self, packages: OpenWrtPackages) -> None:
        """Identify packages by probing specific filesystem paths."""
        # For each attribute we try multiple candidate paths (first match wins).
        # luci-app-attendedsysupgrade changed file locations across LuCI versions:
        #   - Legacy: controller lua file
        #   - Modern LuCI (menu.d): JSON menu descriptor
        #   - Always present: UCI config file created at install time
        check_list: list[tuple[str, str]] = [
            ("/usr/bin/etherwake", "etherwake"),
            ("/usr/bin/wg", "wireguard"),
            # ASU: try all known install paths (opkg & apk / owut)
            ("/etc/config/attendedsysupgrade", "asu"),
            ("/usr/share/luci/menu.d/luci-app-attendedsysupgrade.json", "asu"),
            ("/usr/lib/lua/luci/controller/attendedsysupgrade.lua", "asu"),
            ("/usr/bin/owut", "asu"),
            ("/etc/init.d/adblock", "adblock"),
            ("/etc/init.d/simple-adblock", "simple_adblock"),
            ("/etc/init.d/banip", "ban_ip"),
            ("/etc/init.d/snort", "snort"),
            ("/usr/sbin/tailscale", "tailscale"),
            ("/usr/bin/tailscale", "tailscale"),
            ("/usr/bin/openssl", "openssl_util"),
            ("/bin/openssl", "openssl_util"),
            ("/usr/bin/base64", "coreutils_base64"),
            ("/bin/base64", "coreutils_base64"),
        ]
        for path, attr in check_list:
            if getattr(packages, attr) is not True:
                with contextlib.suppress(Exception):
                    stat = await self._call("file", "stat", {"path": path})
                    if stat and isinstance(stat, dict) and "type" in stat:
                        setattr(packages, attr, True)

    async def _check_packages_from_full_list(self, packages: OpenWrtPackages) -> None:
        """Last resort: check against the full list of installed packages."""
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
            "luci_mod_rpc": "luci-mod-rpc",
            "asu": "luci-app-attendedsysupgrade",
            "adblock": "adblock",
            "simple_adblock": "simple-adblock",
            "ban_ip": "banip",
            "snort": "snort",
            "tailscale": "tailscale",
            "openssl_util": "openssl-util",
            "coreutils_base64": "coreutils-base64",
        }
        for attr, pkg_name in mapping.items():
            if getattr(packages, attr) is not True:
                if pkg_name in ["wireguard", "openvpn"]:
                    setattr(packages, attr, any(pkg_name in p for p in installed))
                elif attr == "asu":
                    setattr(
                        packages,
                        attr,
                        any(
                            p in installed
                            for p in (
                                "luci-app-attendedsysupgrade",
                                "attendedsysupgrade-common",
                                "owut",
                            )
                        ),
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
        # Infer wireless support if iwinfo is present (crucial fallback for restricted ubus)
        if packages.wireless is None and packages.iwinfo:
            packages.wireless = True

        for field in dataclasses.fields(packages):
            if getattr(packages, field.name) is None:
                setattr(packages, field.name, False)
