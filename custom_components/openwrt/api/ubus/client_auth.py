# mypy: disable-error-code="attr-defined,has-type"
"""Authentication and endpoint resolution mixin for UbusClient."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any
from urllib.parse import urlsplit

import aiohttp

from ..base import CONNECT_TIMEOUT, LOGIN_TIMEOUT
from .exceptions import (
    UbusAuthError,
    UbusConnectionError,
    UbusError,
    UbusPackageMissingError,
    UbusSslError,
    UbusTimeoutError,
)

_LOGGER = logging.getLogger(__name__)
UBUS_ID_AUTH = 1
UBUS_STATUS_PERMISSION_DENIED = 6


class UbusClientAuthMixin:
    """Connect, endpoint HTTPS upgrade, and disconnect helpers for UbusClient."""

    async def connect(self) -> bool:
        """Authenticate with ubus."""
        async with self._reauth_lock:
            if self._connected and (time.time() - self._last_connect_time < 5.0):
                _LOGGER.debug(
                    "Ubus already connected recently, skipping re-authentication"
                )
                return True
            try:
                res = await self._connect()
                if res:
                    self._last_connect_time = time.time()
                return res
            except Exception as err:
                self._last_connect_error = err
                raise

    async def _resolve_endpoint(self) -> None:
        """Upgrade to HTTPS if the ubus endpoint redirects there.

        Some hardened OpenWrt setups force HTTPS on uhttpd (``redirect_https``),
        often on a non-standard port, so a plain-http ubus call gets a 3xx to an
        ``https://`` URL. Following that redirect would work, but only after the
        JSON-RPC login (password included) has already crossed the wire in
        cleartext. Instead we probe once with a credential-free GET and, if
        redirected to https, switch scheme/port/path before authenticating.

        Runs at most once per client and is a no-op on stock http-only OpenWrt
        (no redirect) and on explicitly SSL-configured entries.
        """
        if self._endpoint_resolved or self.use_ssl or self.session is None:
            self._endpoint_resolved = True
            return
        try:
            async with self.session.get(
                self._base_url,
                allow_redirects=False,
                ssl=False,
                timeout=aiohttp.ClientTimeout(total=10, sock_connect=CONNECT_TIMEOUT),
            ) as resp:
                location = resp.headers.get("Location", "")
                if resp.status in (301, 302, 307, 308) and location.startswith(
                    "https://"
                ):
                    parsed = urlsplit(location)
                    new_host = parsed.hostname
                    # urlsplit strips brackets off IPv6 literals; restore them
                    # so _base_url rebuilds a valid "https://[addr]:port/…".
                    if new_host and ":" in new_host:
                        new_host = f"[{new_host}]"
                    self.host = new_host or self.host
                    self.port = parsed.port or 443
                    if parsed.path:
                        self._ubus_path = parsed.path
                    self.use_ssl = True
                    _LOGGER.info(
                        "ubus endpoint redirects to HTTPS; upgraded to %s "
                        "(certificate verification stays disabled for the "
                        "common self-signed case unless you enable it)",
                        self._base_url,
                    )
        except (aiohttp.ClientConnectorError, aiohttp.ConnectionTimeoutError):
            # The login goes to the same address, so it would fail the same way.
            raise
        except Exception as err:  # noqa: BLE001
            # Non-fatal: fall back to the configured scheme and let the login
            # attempt surface any real connection error.
            _LOGGER.debug("ubus endpoint redirect probe failed: %s", err)
        self._endpoint_resolved = True

    async def _connect(self) -> bool:
        """Authenticate with ubus."""
        if self.session is None:
            raise UbusError("Session not initialized")
        session = self.session
        payload = self._build_request(
            "call",
            [
                "00000000000000000000000000000000",
                "session",
                "login",
                {"username": self.username, "password": self.password},
            ],
            request_id=UBUS_ID_AUTH,
        )

        try:
            await self._resolve_endpoint()
            async with session.post(
                self._base_url,
                json=payload,
                headers={"Content-Type": "application/json"},
                ssl=self.verify_ssl if self.use_ssl else False,
                timeout=LOGIN_TIMEOUT,
            ) as response:
                raise_fn: Any = getattr(response, "raise_for_status", None)
                if raise_fn is not None:
                    res_raise = raise_fn()
                    if asyncio.iscoroutine(res_raise):
                        await res_raise
                json_fn: Any = getattr(response, "json", None)
                if json_fn is not None:
                    res_json = json_fn()
                    data = await res_json if asyncio.iscoroutine(res_json) else res_json
                else:
                    data = {}
        except TimeoutError as err:
            msg = f"Login timeout for {self.host}"
            raise UbusTimeoutError(msg) from err
        except aiohttp.ClientConnectorError as err:
            msg = f"Cannot connect to {self.host}: {err}"
            raise UbusConnectionError(msg) from err
        except aiohttp.ClientSSLError as err:
            msg = f"SSL error connecting to {self.host}: {err}"
            raise UbusSslError(msg) from err
        except aiohttp.ClientResponseError as err:
            if err.status == 404:
                msg = f"Ubus endpoint not found on {self.host}. Is 'uhttpd-mod-ubus' installed?"
                raise UbusPackageMissingError(
                    msg,
                ) from err
            msg = f"HTTP error {err.status} during login: {err}"
            raise UbusError(msg) from err
        except aiohttp.ClientError as err:
            msg = f"Cannot connect to {self.host}: {err}"
            raise UbusError(msg) from err

        result = data.get("result")
        if not (isinstance(result, list) and result and result[0] == 0):
            _LOGGER.error("Ubus login failed: %s", data)
            # rpcd answers a wrong login with "permission denied". Anything
            # else, like "access denied" while rpcd restarts, is no reason to
            # ask for a new password.
            if not (
                isinstance(result, list)
                and result[:1] == [UBUS_STATUS_PERMISSION_DENIED]
            ):
                msg = f"Login to {self.host} failed: {data}"
                raise UbusError(msg)
            msg = f"Authentication failed for {self.username}@{self.host}. Check credentials."
            raise UbusAuthError(
                msg,
            )

        if isinstance(result, list) and len(result) > 1:
            self._session_id = result[1].get("ubus_rpc_session", "")
        else:
            msg = "No session ID in auth response"
            raise UbusAuthError(msg)

        self._connected = True
        _LOGGER.debug(
            "Authenticated with %s, session: %s...",
            self.host,
            self._session_id[:8],
        )
        return True

    async def disconnect(self) -> None:
        """Log out from ubus and cleanup."""
        # Shared session managed by HA
        self._connected = False
