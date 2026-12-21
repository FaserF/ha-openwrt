# mypy: disable-error-code="attr-defined,has-type,assignment"
"""Endpoint probing helpers for OpenWrt authentication flow."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import socket
from typing import Any

import aiohttp

from ..const import (
    CONNECTION_TYPE_LUCI_RPC,
    CONNECTION_TYPE_UAPI,
    CONNECTION_TYPE_UBUS,
)

_LOGGER = logging.getLogger(__name__)


def _get_clientsession(*args: Any, **kwargs: Any) -> Any:
    from .. import config_flow

    return config_flow.async_get_clientsession(*args, **kwargs)


class AuthProbeMixin:
    """OpenWrt HTTP/RPC endpoint probing helpers."""

    async def _async_probe_openwrt(
        self,
        host: str,
        hostname: str | None = None,
    ) -> list[str]:
        """Probe a host to see if it responds like OpenWrt (LuCI/UBus)."""
        _LOGGER.debug("Probing %s (%s) for OpenWrt endpoints", host, hostname)

        if self._is_excluded(host, hostname):
            return []

        found_methods = []
        session = _get_clientsession(self.hass)

        if await self._probe_luci(host, session):
            found_methods.append(CONNECTION_TYPE_LUCI_RPC)
        if await self._probe_ubus(host, session):
            found_methods.append(CONNECTION_TYPE_UBUS)
        if await self._probe_uapi(host, session):
            found_methods.append(CONNECTION_TYPE_UAPI)

        return list(set(found_methods))

    async def _probe_uapi(self, host: str, session: aiohttp.ClientSession) -> bool:
        """Check for uapi REST API presence."""
        for scheme in ("https", "http"):
            url = f"{scheme}://{host}/api/v4/healthz"
            with contextlib.suppress(Exception):
                async with asyncio.timeout(2):
                    async with session.get(url, ssl=False) as resp:
                        if resp.status == 200:
                            data = await resp.json(content_type=None)
                            if isinstance(data, dict) and data.get("status") == "ok":
                                return True
        return False

    async def _probe_luci(self, host: str, session: aiohttp.ClientSession) -> bool:
        """Check for LuCI presence."""
        luci_url = f"http://{host}/cgi-bin/luci/"
        with contextlib.suppress(Exception):
            async with asyncio.timeout(2):
                async with session.get(luci_url, allow_redirects=True) as resp:
                    server = resp.headers.get("Server", "").lower()
                    if "valetudo" in server or "valetudo" in resp.headers:
                        return False

                    text = await resp.text()
                    if any(
                        s in text.lower()
                        for s in ["valetudo", "dreame", "roborock", "vacuum"]
                    ):
                        return False

                    patterns = [
                        "luci - openwrt",
                        "<title>luci",
                        "ubus rpc",
                        "luci-static/",
                    ]
                    if any(p in text.lower() for p in patterns) or "uhttpd" in server:
                        return True

        asset_url = f"http://{host}/luci-static/resources/luci.js"
        with contextlib.suppress(Exception):
            async with asyncio.timeout(2):
                async with session.get(asset_url) as resp:
                    if resp.status == 200 and "LuCI." in await resp.text():
                        return True

        return False

    async def _probe_ubus(self, host: str, session: aiohttp.ClientSession) -> bool:
        """Check for UBus presence."""
        ubus_url = f"http://{host}/ubus"
        with contextlib.suppress(Exception):
            async with asyncio.timeout(2):
                async with session.post(ubus_url, json={}) as resp:
                    content_type = resp.headers.get("Content-Type", "").lower()
                    server = resp.headers.get("Server", "").lower()

                    if "valetudo" in server or "valetudo" in resp.headers:
                        return False

                    if resp.status in (200, 405):
                        if "json" not in content_type and resp.status == 405:
                            return False

                        if resp.status == 200:
                            text = (await resp.text()).lower()
                            if any(s in text for s in ["valetudo", "vacuum", "dreame"]):
                                return False
                            try:
                                if not isinstance(await resp.json(), dict):
                                    return False
                            except Exception:
                                return False
                        return True

                    with contextlib.suppress(Exception):
                        if (
                            isinstance(await resp.json(), dict)
                            and "jsonrpc" in await resp.json()
                        ):
                            return True
        return False

    async def _async_discover_router(self) -> str | None:
        """Try to discover an OpenWrt router on common gateway IPs."""
        potential_hosts = ["192.168.1.1", "192.168.0.1", "10.0.0.1"]

        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(0.5)
            s.connect(("8.8.8.8", 80))
            local_ip = s.getsockname()[0]
            s.close()

            parts = local_ip.split(".")
            if len(parts) == 4:
                for suffix in ["1", "254"]:
                    gateway_ip = ".".join([*parts[:-1], suffix])
                    if gateway_ip not in potential_hosts:
                        potential_hosts.append(gateway_ip)
        except Exception as err:
            _LOGGER.debug("Could not determine local gateway for discovery: %s", err)

        tasks = [self._async_probe_openwrt(host) for host in potential_hosts]
        results = await asyncio.gather(*tasks)

        for host, found in zip(potential_hosts, results, strict=False):
            if found:
                return host

        return None
