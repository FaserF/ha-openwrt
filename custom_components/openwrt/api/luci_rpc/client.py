# mypy: disable-error-code="attr-defined"
from __future__ import annotations

import asyncio
import logging
import shlex
from typing import Any

import aiohttp

from ..base import LOGIN_TIMEOUT, OpenWrtClient
from ..provisioning import build_provision_script
from .devices import LuciRpcDevicesMixin
from .exceptions import (
    LuciRpcAuthError,
    LuciRpcConnectionError,
    LuciRpcError,
    LuciRpcPackageMissingError,
    LuciRpcSslError,
    LuciRpcTimeoutError,
)
from .features import LuciRpcFeaturesMixin
from .network import LuciRpcNetworkMixin
from .packages import LuciRpcPackagesMixin
from .system import LuciRpcSystemMixin
from .uci import LuciRpcUciMixin

_LOGGER = logging.getLogger(__name__)


class LuciRpcClient(
    LuciRpcSystemMixin,
    LuciRpcNetworkMixin,
    LuciRpcDevicesMixin,
    LuciRpcFeaturesMixin,
    LuciRpcPackagesMixin,
    LuciRpcUciMixin,
    OpenWrtClient,
):
    """Client for OpenWrt LuCI RPC API."""

    def __init__(
        self,
        hass: Any,
        session: Any,
        host: str,
        username: str,
        password: str,
        port: int = 80,
        use_ssl: bool = False,
        verify_ssl: bool = False,
        dhcp_software: str = "auto",
        trust_stale_arp: bool = True,
        trust_bridge_fdb: bool = True,
    ) -> None:
        """Initialize the LuCI RPC client."""
        super().__init__(
            hass,
            session,
            host,
            username,
            password,
            port,
            use_ssl,
            verify_ssl,
            dhcp_software,
            trust_stale_arp,
            trust_bridge_fdb,
        )
        self._auth_token: str = ""

        self._rpc_id: int = 0
        self._semaphore = asyncio.Semaphore(5)
        # Serialises re-login after a 403 so parallel calls share one new session
        self._reauth_lock = asyncio.Lock()

    @property
    def _base_url(self) -> str:
        """Return base URL for LuCI."""
        scheme = "https" if self.use_ssl else "http"
        return f"{scheme}://{self.host}:{self.port}"

    async def _rpc_call(
        self,
        endpoint: str,
        method: str,
        params: list[Any] | None = None,
        reauthenticated: bool = False,
        retry: bool = True,
    ) -> Any:
        """Make a LuCI JSON-RPC call."""
        if self.session is None:
            raise LuciRpcError("Session not initialized")
        session = self.session
        self._rpc_id += 1

        url = f"{self._base_url}/cgi-bin/luci/rpc/{endpoint}"
        # Remember the token this request carries, so a 403 can tell whether
        # another call has already logged in again since it was sent.
        token = self._auth_token
        if token:
            url += f"?auth={token}"

        payload = {
            "id": self._rpc_id,
            "method": method,
            "params": params or [],
        }

        reauth_needed = False
        data: dict[str, Any] = {}
        try:
            async with self._semaphore:
                async with session.post(
                    url,
                    json=payload,
                    headers={"Content-Type": "application/json"},
                    ssl=self.verify_ssl if self.use_ssl else False,
                ) as response:
                    if response.status == 403:
                        # Retry once even without a token: a call sent while
                        # another one was mid-login carried none at all.
                        if retry and not reauthenticated:
                            reauth_needed = True
                        else:
                            msg = f"Access denied to LuCI RPC on {self.host}"
                            raise LuciRpcError(msg)
                    else:
                        response.raise_for_status()

                        # Check content type to ensure it's JSON
                        content_type = response.headers.get("Content-Type", "").lower()
                        if "application/json" not in content_type:
                            text = await response.text()
                            if "<html" in text.lower():
                                _LOGGER.debug(
                                    "Received HTML instead of JSON from LuCI RPC: %s",
                                    text[:200],
                                )
                                msg = "LuCI RPC returned HTML instead of JSON. Is 'luci-mod-rpc' installed?"
                                raise LuciRpcPackageMissingError(msg)
                            msg = (
                                f"Unexpected content type from LuCI RPC: {content_type}"
                            )
                            raise LuciRpcError(msg)

                        data = await response.json()

            if reauth_needed:
                async with self._reauth_lock:
                    # An expired token fails every in-flight call at once. Only
                    # the first to get here logs in; the rest reuse its token
                    # instead of each opening another rpcd session. The old token
                    # stays until a login succeeds, so if this login fails the
                    # next caller in line tries again rather than going tokenless.
                    if self._auth_token == token:
                        await self.connect()
                return await self._rpc_call(
                    endpoint,
                    method,
                    params,
                    reauthenticated=True,
                )

        except TimeoutError:
            msg = f"Timeout communicating with LuCI on {self.host}"
            # Not chained: aiohttp's connection timeout text holds the URL, token included.
            raise LuciRpcTimeoutError(msg) from None
        except aiohttp.ClientConnectorError as err:
            msg = f"Cannot connect to LuCI on {self.host}: {err}"
            raise LuciRpcConnectionError(msg) from err
        except aiohttp.ClientSSLError as err:
            msg = f"SSL error connecting to LuCI on {self.host}: {err}"
            raise LuciRpcSslError(msg) from err
        except aiohttp.ClientError as err:
            # aiohttp's error text includes the URL, which carries the session token.
            detail = str(err).replace(token, "**REDACTED**") if token else str(err)
            if retry and not reauthenticated:
                _LOGGER.debug(
                    "LuCI RPC connection error (%s), retrying after session reset",
                    detail,
                )
                await self.disconnect()
                return await self._rpc_call(
                    endpoint,
                    method,
                    params,
                    reauthenticated=True,
                )
            self._connected = False
            msg = f"Communication error: {detail}"
            # Not chained, so a traceback can't show the token either.
            raise LuciRpcError(msg) from None

        return data.get("result")

    async def execute_command(self, command: str) -> str:
        """Execute a command via LuCI RPC sys.exec with fallback to ubus file.exec."""
        # 1. Try sys.exec
        try:
            escaped_cmd = command.replace("'", "'\\''")
            out = await self._rpc_call(
                "sys", "exec", [f"/bin/sh -c '{escaped_cmd}' 2>&1"]
            )
            if out is not None:
                return out
        except (
            LuciRpcTimeoutError,
            LuciRpcConnectionError,
            LuciRpcSslError,
            LuciRpcAuthError,
        ):
            raise
        except Exception as err:
            _LOGGER.debug(
                "Command failed via LuCI RPC sys.exec: %s. Trying fallback.", err
            )

        # 2. Fallback to LuCI RPC ubus call -> file:exec
        try:
            res = await self._rpc_call(
                "ubus",
                "call",
                [
                    "file",
                    "exec",
                    {"command": "/bin/sh", "params": ["-c", command.strip()]},
                ],
            )
            if isinstance(res, dict):
                stdout = str(res.get("stdout") or "").strip()
                stderr = str(res.get("stderr") or "").strip()
                if stderr and not stdout:
                    _LOGGER.debug("LuCI RPC file.exec stderr: %s", stderr)
                return stdout or stderr
        except (
            LuciRpcTimeoutError,
            LuciRpcConnectionError,
            LuciRpcSslError,
            LuciRpcAuthError,
        ):
            raise
        except Exception as err:
            _LOGGER.debug(
                "Command failed via LuCI RPC ubus file.exec fallback: %s", err
            )

        return ""

    async def file_exec(
        self, command: str, params: list[str] | None = None
    ) -> dict[str, Any]:
        """Execute a binary via the existing sys.exec/shell path on LuCI RPC.

        Calling file.exec directly with an arbitrary binary fails unless that binary
        is explicitly listed in the rpcd file ACL. Routing through execute_command()
        uses /bin/sh (which IS in the ACL) and avoids that restriction.
        """
        import shlex

        parts = [command] + (params or [])
        cmd = " ".join(shlex.quote(p) for p in parts)
        output = await self.execute_command(f"{cmd}; echo __HA_RC__$?")
        if not output:
            return {}
        # Use partition() rather than splitlines() so the sentinel is found even when
        # the command output does not end with a newline (e.g. nlbw outputs compact
        # JSON without a trailing \n, causing the sentinel to land on the same line).
        rc = 0
        if "__HA_RC__" in output:
            body, _, rc_part = output.partition("__HA_RC__")
            try:
                rc = int(rc_part.strip())
            except ValueError:
                rc = 1
            stdout = body.rstrip("\n")
        else:
            stdout = output.strip()
        # execute_command merges stdout+stderr; classify permission errors as stderr
        # so callers can distinguish them from normal (possibly empty-stdout) output.
        lower = stdout.lower()
        if "permission denied" in lower or "access denied" in lower:
            return {"code": rc or 1, "stdout": "", "stderr": stdout}
        return {"code": rc, "stdout": stdout, "stderr": ""}

    async def read_file(self, path: str) -> str | None:
        """Read a file via LuCI RPC (cat through sys.exec)."""
        import shlex

        out = await self.execute_command(f"cat {shlex.quote(path)} 2>/dev/null")
        return out if out else None

    async def user_exists(self, username: str) -> bool:
        """Check if a system user exists on the device."""
        # 1. Try via LuCI RPC (often more restricted than ubus, but let's try reading passwd)
        try:
            res = await self.execute_command(
                f"grep -q {shlex.quote(f'^{username}:')} /etc/passwd && echo 'exists'",
            )
            if res and isinstance(res, str) and "exists" in res:
                return True
        except Exception as err:
            _LOGGER.debug("user_exists failed: %s", err or type(err).__name__)

        # 2. Fallback to base method
        return await super().user_exists(username)

    async def provision_user(
        self,
        username: str,
        password: str,
    ) -> tuple[bool, str | None]:
        """Create a dedicated system user and configure RPC permissions via LuCI RPC."""
        # Use the harmonized provisioning script from base
        script = build_provision_script(username, password)
        try:
            output = await self.execute_command(script)

            if output is None:
                output = ""

            if output:
                _LOGGER.debug(
                    "Provisioning output for %s via LuCI RPC: %s",
                    username,
                    output,
                )

            if "Provisioning SUCCESS" in output:
                return True, None

            if "LOG: FAIL:" in output:
                fail_msg = output.split("LOG: FAIL:")[1].splitlines()[0].strip()
                _LOGGER.error("Provisioning failed via LuCI RPC: %s", fail_msg)
                return False, fail_msg

            # Empty output usually means permission denied (sys.exec)
            if not output:
                _LOGGER.warning(
                    "Provisioning for %s returned empty output. "
                    "This typically means the current user ('%s') lacks "
                    "'sys.exec' RPC permission. "
                    "Provisioning must be run as 'root'.",
                    username,
                    self.username,
                )
                return (
                    False,
                    (
                        f"Provisioning failed: empty response from LuCI sys.exec. "
                        f"Ensure '{self.username}' has sys.exec permission, "
                        "or run provisioning as 'root'."
                    ),
                )

            return (
                False,
                "Provisioning script returned failure without specific error via LuCI RPC. Check router logs (logread).",
            )
        except LuciRpcError as err:
            msg = (
                f"Provisioning failed: '{self.username}' lacks 'sys.exec' RPC permission. "
                "Switch to 'root' or grant exec rights to this user."
            )
            _LOGGER.error("%s (%s)", msg, err)
            return False, msg
        except Exception as err:
            _LOGGER.exception(
                "Failed to provision user %s via LuCI RPC: %s", username, err
            )
            return False, str(err)

    async def connect(self) -> bool:
        """Authenticate with LuCI."""
        try:
            return await self._connect()
        except Exception as err:
            self._last_connect_error = err
            raise

    async def _connect(self) -> bool:
        """Authenticate with LuCI."""
        if self.session is None:
            raise LuciRpcError("Session not initialized")
        session = self.session
        self._rpc_id += 1

        url = f"{self._base_url}/cgi-bin/luci/rpc/auth"
        payload = {
            "id": self._rpc_id,
            "method": "login",
            "params": [self.username, self.password],
        }

        try:
            async with session.post(
                url,
                json=payload,
                headers={"Content-Type": "application/json"},
                ssl=self.verify_ssl if self.use_ssl else False,
                timeout=LOGIN_TIMEOUT,
            ) as response:
                if response.status == 404:
                    msg = (
                        "LuCI RPC auth endpoint not found. Is 'luci-mod-rpc' installed?"
                    )
                    raise LuciRpcPackageMissingError(
                        msg,
                    )
                response.raise_for_status()

                # Check content type to ensure it's JSON
                content_type = response.headers.get("Content-Type", "").lower()
                if "application/json" not in content_type:
                    text = await response.text()
                    if "<html" in text.lower():
                        _LOGGER.debug(
                            "Received HTML instead of JSON from LuCI Auth: %s",
                            text[:200],
                        )
                        msg = "LuCI Auth returned HTML instead of JSON. Is 'luci-mod-rpc' installed?"
                        raise LuciRpcPackageMissingError(
                            msg,
                        )
                    msg = f"Unexpected content type from LuCI Auth: {content_type}"
                    raise LuciRpcError(
                        msg,
                    )

                data = await response.json()
        except TimeoutError as err:
            msg = f"Login timeout for LuCI on {self.host}"
            raise LuciRpcTimeoutError(msg) from err
        except aiohttp.ClientConnectorError as err:
            msg = f"Cannot connect to LuCI: {err}"
            raise LuciRpcConnectionError(msg) from err
        except aiohttp.ClientSSLError as err:
            msg = f"SSL error connecting to LuCI: {err}"
            raise LuciRpcSslError(msg) from err
        except aiohttp.ClientError as err:
            msg = f"Cannot connect: {err}"
            raise LuciRpcError(msg) from err

        # LuCI answers a wrong login with no token and no error. While rpcd is
        # stopped, the login crashes and answers with an error instead, which is
        # no reason to ask for a new password.
        if data.get("error") is not None:
            msg = f"Login to LuCI on {self.host} failed: {data['error']}"
            raise LuciRpcError(msg)

        result = data.get("result")
        if not result or result == "null":
            _LOGGER.error("LuCI RPC auth returned no token: %s", data)
            msg = f"Authentication failed for {self.username}@{self.host}. Check credentials."
            raise LuciRpcAuthError(
                msg,
            )

        self._auth_token = result
        self._connected = True
        _LOGGER.debug("Authenticated with LuCI on %s", self.host)
        return True

    async def disconnect(self) -> None:
        """Disconnect and cleanup."""
        # Shared session managed by HA, no need to close
        self._connected = False
