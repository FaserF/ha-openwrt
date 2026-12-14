"""HTTP client for OpenWrt uapi REST API."""

from __future__ import annotations

import asyncio
import logging
import ssl
from typing import Any

import aiohttp

from ..base import OpenWrtClient
from ..models import OpenWrtPermissions
from .exceptions import (
    UapiAuthError,
    UapiConnectionError,
    UapiError,
    UapiNotFoundError,
    UapiPermissionError,
    UapiSslError,
    UapiTimeoutError,
)
from .features import UapiFeaturesMixin
from .network import UapiNetworkMixin
from .system import UapiSystemMixin

_LOGGER = logging.getLogger(__name__)


class UapiClient(
    UapiSystemMixin,
    UapiNetworkMixin,
    UapiFeaturesMixin,
    OpenWrtClient,
):
    """Client for OpenWrt uapi REST API (/api/v4)."""

    def __init__(
        self,
        hass: Any,
        session: aiohttp.ClientSession | None,
        host: str,
        api_token: str,
        port: int = 443,
        use_ssl: bool = True,
        verify_ssl: bool = False,
        uapi_path: str = "/api/v4",
        dhcp_software: str = "auto",
        trust_stale_arp: bool = True,
        trust_bridge_fdb: bool = True,
    ) -> None:
        """Initialize the uapi client."""
        super().__init__(
            hass=hass,
            session=session,
            host=host,
            username="uapi",
            password=api_token,
            port=port,
            use_ssl=use_ssl,
            verify_ssl=verify_ssl,
            dhcp_software=dhcp_software,
            trust_stale_arp=trust_stale_arp,
            trust_bridge_fdb=trust_bridge_fdb,
        )
        self._api_token = api_token
        self._uapi_path = uapi_path.rstrip("/") or "/api/v4"
        self._scopes: list[str] = []
        self._semaphore = asyncio.Semaphore(5)

    @property
    def _base_url(self) -> str:
        """Return base URL for uapi endpoint."""
        scheme = "https" if self.use_ssl else "http"
        return f"{scheme}://{self.host}:{self.port}{self._uapi_path}"

    def _headers(self) -> dict[str, str]:
        """Return authorization headers."""
        return {
            "Authorization": f"Bearer {self._api_token}",
            "Accept": "application/json",
        }

    async def _request(
        self,
        method: str,
        path: str,
        json_data: dict[str, Any] | None = None,
    ) -> Any:
        """Execute an HTTP request against uapi."""
        if self.session is None:
            raise UapiError("Session not initialized")

        url = f"{self._base_url}{path}"
        ssl_opt: bool | None = None if self.verify_ssl else False

        try:
            async with (
                self._semaphore,
                asyncio.timeout(15),
                self.session.request(
                    method,
                    url,
                    headers=self._headers(),
                    json=json_data,
                    ssl=ssl_opt,
                ) as resp,
            ):
                if resp.status == 401:
                    raise UapiAuthError("Invalid or expired uapi bearer token")
                if resp.status == 403:
                    raise UapiPermissionError(f"Insufficient scope for {path}")
                if resp.status == 404:
                    raise UapiNotFoundError(f"Endpoint or resource not found: {path}")
                if resp.status >= 400:
                    text = await resp.text()
                    raise UapiError(f"uapi HTTP {resp.status} on {path}: {text[:200]}")
                if resp.status == 204:
                    return None
                return await resp.json(content_type=None)
        except UapiError:
            raise
        except TimeoutError as err:
            raise UapiTimeoutError(f"Timeout calling {url}") from err
        except aiohttp.ClientSSLError as err:
            raise UapiSslError(f"SSL error calling {url}: {err}") from err
        except ssl.SSLError as err:
            raise UapiSslError(f"SSL error calling {url}: {err}") from err
        except aiohttp.ClientError as err:
            raise UapiConnectionError(f"Connection error calling {url}: {err}") from err

    async def _request_optional(
        self,
        method: str,
        path: str,
        json_data: dict[str, Any] | None = None,
    ) -> Any:
        """Execute a request, returning None on 403/404 or transient errors."""
        try:
            return await self._request(method, path, json_data=json_data)
        except (UapiPermissionError, UapiNotFoundError) as err:
            _LOGGER.debug("Optional uapi call %s %s skipped: %s", method, path, err)
            return None
        except UapiError as err:
            _LOGGER.debug("Optional uapi call %s %s failed: %s", method, path, err)
            return None

    async def connect(self) -> bool:
        """Verify uapi health and bearer token via /healthz and /uapi/whoami."""
        health = await self._request("GET", "/healthz")
        if not isinstance(health, dict) or health.get("status") != "ok":
            raise UapiConnectionError("uapi /healthz did not report ok")

        whoami = await self._request("GET", "/uapi/whoami")
        if isinstance(whoami, dict):
            scopes = whoami.get("scopes") or []
            self._scopes = [str(s) for s in scopes] if isinstance(scopes, list) else []
        self._connected = True
        return True

    async def disconnect(self) -> None:
        """Disconnect client."""
        self._connected = False

    def _has_scope(self, domain: str, access: str = "ro") -> bool:
        """Check whether token scopes cover a given domain and access level."""
        for scope in self._scopes:
            if scope == "*:rw":
                return True
            if access == "ro" and scope == "*:ro":
                return True
            if scope == f"{domain}:rw":
                return True
            if access == "ro" and scope == f"{domain}:ro":
                return True
            if scope.startswith(f"{domain}:") and (
                scope.endswith(":rw") or (access == "ro" and scope.endswith(":ro"))
            ):
                return True
        return False

    async def check_permissions(self) -> OpenWrtPermissions:
        """Map uapi token scopes from /uapi/whoami to OpenWrtPermissions."""
        if not self._scopes:
            whoami = await self._request_optional("GET", "/uapi/whoami")
            if isinstance(whoami, dict):
                scopes = whoami.get("scopes") or []
                self._scopes = (
                    [str(s) for s in scopes] if isinstance(scopes, list) else []
                )

        return OpenWrtPermissions(
            read_system=self._has_scope("system", "ro"),
            write_system=self._has_scope("system", "rw"),
            read_network=self._has_scope("network", "ro"),
            write_network=self._has_scope("network", "rw"),
            read_firewall=self._has_scope("firewall", "ro"),
            write_firewall=self._has_scope("firewall", "rw"),
            read_wireless=self._has_scope("wireless", "ro"),
            write_wireless=self._has_scope("wireless", "rw"),
            read_services=self._has_scope("uapi", "ro"),
            write_services=self._has_scope("uapi", "rw"),
            read_sqm=self._has_scope("sqm", "ro"),
            write_sqm=self._has_scope("sqm", "rw"),
            read_vpn=self._has_scope("network", "ro"),
            write_vpn=self._has_scope("network", "rw"),
            read_mwan=self._has_scope("mwan3", "ro"),
            read_devices=self._has_scope("dhcp", "ro"),
        )
