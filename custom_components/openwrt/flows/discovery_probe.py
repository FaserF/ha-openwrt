# mypy: disable-error-code="attr-defined,has-type,assignment"
"""Host exclusion, reachability, and probe helpers for OpenWrt discovery flow."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import socket
from collections.abc import Mapping
from typing import Any

from homeassistant.const import CONF_HOST
from homeassistant.util.network import is_ip_address

from ..const import CONNECTION_TYPE_SSH, CONNECTION_TYPE_UBUS, DOMAIN

_LOGGER = logging.getLogger(__name__)


class DiscoveryProbeMixin:
    """Host filtering, TCP reachability, and router probing helpers."""

    def _is_excluded(
        self,
        host: str,
        hostname: str | None = None,
        properties: Mapping[str, Any] | None = None,
    ) -> bool:
        """Centralized check for non-router OpenWrt devices like vacuums."""
        exclusions = [
            "valetudo",
            "vacuum",
            "dreame",
            "roborock",
            "cleaner",
            "mop",
            "robot",
            "airpurifier",
            "washer",
            "dryer",
            "fridge",
            "oven",
            "camera",
            "tuya",
            "broadlink",
            "shelly",
            "opnsense",
            "pfsense",
            "fortigate",
            "mikrotik",
            "ubnt",
            "unifi",
            "tplink",
            "asuswrt",
            "ddwrt",
            "padavan",
            "proxmox",
            "esxi",
            "truenas",
            "freenas",
        ]

        search_target = ""
        if hostname:
            search_target += hostname.lower()
        if properties:
            for val in properties.values():
                if isinstance(val, str):
                    search_target += " " + val.lower()

        if any(exc in search_target for exc in exclusions):
            _LOGGER.info(
                "Definitively excluded %s (%s) as a non-router device",
                host,
                hostname,
            )
            return True

        return False

    async def _async_probe_router(
        self,
        host: str,
        hostname: str | None = None,
    ) -> dict[str, Any] | None:
        """Probe a host and return metadata if it's OpenWrt."""
        _LOGGER.debug("Probing router logic for %s (hint: %s)", host, hostname)

        if self._is_excluded(host, hostname):
            return None

        effective_hostname = hostname
        if not effective_hostname or effective_hostname == host:
            try:
                loop = asyncio.get_running_loop()
                async with self._reverse_dns_limit:
                    result = await loop.run_in_executor(
                        None, socket.gethostbyaddr, host
                    )
                effective_hostname = result[0]
            except Exception:
                effective_hostname = effective_hostname or host

        if self._is_excluded(host, effective_hostname):
            return None

        if not await self._async_check_reachable(
            host, CONNECTION_TYPE_UBUS
        ) and not await self._async_check_reachable(host, CONNECTION_TYPE_SSH):
            return None

        capabilities = []
        best_method = None

        probed_methods = await self._async_probe_openwrt(host, effective_hostname)
        if probed_methods:
            capabilities.extend(probed_methods)
            if CONNECTION_TYPE_UBUS in probed_methods:
                best_method = CONNECTION_TYPE_UBUS
            else:
                best_method = probed_methods[0]

        if await self._async_check_reachable(host, CONNECTION_TYPE_SSH):
            if "ssh" not in capabilities:
                capabilities.append("ssh")
            if not best_method:
                best_method = "ssh"

        if best_method:
            return {
                "host": host,
                "hostname": effective_hostname,
                "capabilities": capabilities,
                "method": best_method,
            }

        return None

    async def _async_check_reachable(self, host: str, connection_type: str) -> bool:
        """Check if the host is reachable on the expected ports."""
        ports = [22] if connection_type == CONNECTION_TYPE_SSH else [80, 443]
        if ":" in host:
            with contextlib.suppress(ValueError):
                host_part, port_str = host.split(":")
                ports = [int(port_str)]
                host = host_part

        for port in ports:
            try:
                async with asyncio.timeout(1.5):
                    reader, writer = await asyncio.open_connection(host, port)
                    if port == 22:
                        try:
                            banner = await reader.read(100)
                            banner_str = banner.decode("utf-8", errors="ignore").lower()
                            if (
                                "dropbear" not in banner_str
                                and "openwrt" not in banner_str
                            ):
                                _LOGGER.debug(
                                    "Excluded %s: SSH banner '%s' does not look like OpenWrt",
                                    host,
                                    banner_str.strip(),
                                )
                                writer.close()
                                await writer.wait_closed()
                                continue
                        except Exception as err:
                            _LOGGER.debug("_async_check_reachable failed: %s", err or type(err).__name__)
                    writer.close()
                    await writer.wait_closed()
                    return True
            except (
                TimeoutError,
                socket.gaierror,
                ConnectionRefusedError,
                OSError,
            ):
                continue
        return False

    def _host_update(self, unique_id: str, host: str) -> dict[str, Any] | None:
        """Return the host update for the router this discovery matched."""
        entry = self.hass.config_entries.async_entry_for_domain_unique_id(
            DOMAIN, unique_id
        )
        bare_host = host.strip("[]")
        formatted_host = f"[{bare_host}]" if ":" in bare_host else bare_host
        if entry is None:
            return {CONF_HOST: formatted_host}
        if not is_ip_address(entry.data.get(CONF_HOST, "").strip("[]")):
            return None
        return {CONF_HOST: formatted_host}
