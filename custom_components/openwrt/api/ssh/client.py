# mypy: disable-error-code="attr-defined"
from __future__ import annotations

import asyncio
import contextlib
import logging
import shlex
import socket
import time
from typing import Any

import paramiko
from homeassistant.helpers import storage

from ..base import (
    CONNECT_TIMEOUT,
    OpenWrtClient,
)
from ..provisioning import build_provision_script
from .client_probes import SshClientProbesMixin
from .devices import SshDevicesMixin
from .exceptions import (
    SshAuthError,
    SshConnectionError,
    SshError,
    SshTimeoutError,
)
from .features import SshFeaturesMixin
from .network import SshNetworkMixin
from .system import SshSystemMixin

_LOGGER = logging.getLogger(__name__)


class SshClient(
    SshClientProbesMixin,
    SshSystemMixin,
    SshNetworkMixin,
    SshDevicesMixin,
    SshFeaturesMixin,
    OpenWrtClient,
):
    """OpenWrt SSH client."""

    def __init__(
        self,
        hass: Any,
        session: Any,
        host: str,
        username: str,
        password: str,
        port: int = 22,
        use_ssl: bool = False,
        verify_ssl: bool = False,
        ssh_key: str | None = None,
        dhcp_software: str = "auto",
        trust_stale_arp: bool = True,
        trust_bridge_fdb: bool = True,
    ) -> None:
        """Initialize the SSH client."""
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
        self._ssh_key = ssh_key
        self._client: Any = None
        self._connection_lock = asyncio.Lock()

    async def _run_executor(self, func: Any, on_cancel: Any = None) -> Any:
        """Keep ownership until a blocking SSH operation finishes, even on cancellation."""
        future = asyncio.get_running_loop().run_in_executor(None, func)
        try:
            return await asyncio.shield(future)
        except asyncio.CancelledError:
            if on_cancel is not None:
                with contextlib.suppress(Exception):
                    on_cancel()
            try:
                await future
            except Exception:
                _LOGGER.debug("SSH worker failed during cancellation", exc_info=True)
            raise

    async def _exec(self, command: str, retry: bool = True, timeout: float = 15) -> str:
        async with self._connection_lock:
            return await self._exec_locked(command, retry, timeout)

    async def _exec_locked(
        self, command: str, retry: bool = True, timeout: float = 15
    ) -> str:
        """Execute a command via SSH and return stdout."""

        active_channel: list[Any] = [None]

        def _abort_channel() -> None:
            ch = active_channel[0]
            if ch is not None:
                with contextlib.suppress(Exception):
                    ch.close()

        def _run() -> str:
            if self._client is None:
                msg = "Not connected"
                raise SshError(msg)
            _stdin, stdout, stderr = self._client.exec_command(command, timeout=timeout)
            channel = stdout.channel
            active_channel[0] = channel
            # Read streams to prevent blocking
            out_bytes = stdout.read()
            err_bytes = stderr.read()
            # Bound exit status wait even if EOF arrives without exit_status/channel close
            deadline = time.monotonic() + max(timeout, 0.1)
            while not channel.exit_status_ready():
                if time.monotonic() >= deadline:
                    with contextlib.suppress(Exception):
                        channel.close()
                    msg = f"SSH command timed out waiting for exit status after {timeout}s"
                    raise TimeoutError(msg)
                time.sleep(0.05)
            exit_code = channel.recv_exit_status()
            output = out_bytes.decode("utf-8", errors="replace")
            error = err_bytes.decode("utf-8", errors="replace")
            if exit_code != 0 or error:
                _LOGGER.debug(
                    "SSH command '%s' returned %d. Stdout: '%s', Stderr: '%s'",
                    command[:100] + "..." if len(command) > 100 else command,
                    exit_code,
                    output.strip(),
                    error.strip(),
                )
            return output or error

        try:
            return await self._run_executor(_run, on_cancel=_abort_channel)
        except Exception as err:
            _LOGGER.debug("SSH command failed, marking as disconnected: %s", err)
            self._connected = False
            if self._client:
                with contextlib.suppress(Exception):
                    self._client.close()
                self._client = None

            # A timeout does not mean the connection dropped: the command may
            # still be running on the router, so running it again is unsafe.
            if retry and not isinstance(err, TimeoutError):
                _LOGGER.debug("Attempting to reconnect and retry SSH command...")
                try:
                    if await self._connect_locked():
                        return await self._exec_locked(
                            command, retry=False, timeout=timeout
                        )
                except Exception as reconnect_err:
                    _LOGGER.debug(
                        "SSH reconnection failed during retry: %s",
                        reconnect_err,
                    )
                    if isinstance(reconnect_err, SshError):
                        raise
                    raise SshConnectionError(
                        f"SSH connection failed: {reconnect_err}"
                    ) from reconnect_err

            if isinstance(err, SshError):
                raise
            raise SshConnectionError(
                f"SSH command failed: {str(err) or type(err).__name__}"
            ) from err

    async def execute_command(self, command: str, timeout: float = 15) -> str:
        """Execute a command via SSH."""
        return await self._exec(command, timeout=timeout)

    async def file_exec(
        self,
        command: str,
        params: list[str] | None = None,
        *,
        retry: bool = True,
    ) -> dict[str, Any]:
        """Execute a binary directly via SSH, returning a file.exec-compatible dict."""

        parts = [command] + (params or [])
        cmd = " ".join(shlex.quote(p) for p in parts)
        output = await self._exec(f"{cmd} 2>&1; echo __HA_RC__$?", retry=retry)
        if not output:
            return {}
        # Use partition() rather than splitlines() so the sentinel is found even when
        # the command output does not end with a newline.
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
        if rc != 0:
            return {"code": rc, "stdout": "", "stderr": stdout}
        return {"code": rc, "stdout": stdout, "stderr": ""}

    async def read_file(self, path: str) -> str | None:
        """Read a file over SSH via cat (SSH is inherently a shell session)."""
        out = await self._exec(f"cat {shlex.quote(path)} 2>/dev/null")
        return out if out else None

    async def provision_user(
        self,
        username: str,
        password: str,
    ) -> tuple[bool, str | None]:
        """Create a dedicated system user and configure RPC permissions via SSH."""
        # Use the harmonized provisioning script from base
        script = build_provision_script(username, password)
        try:
            output = await self._exec(script)

            if output is None:
                output = ""

            if output:
                _LOGGER.debug(
                    "Provisioning output for %s via SSH: %s",
                    username,
                    output,
                )

            if "Provisioning SUCCESS" in output:
                return True, None

            if "LOG: FAIL:" in output:
                fail_msg = output.split("LOG: FAIL:")[1].splitlines()[0].strip()
                _LOGGER.error("Provisioning failed via SSH: %s", fail_msg)
                return False, fail_msg

            # Empty output usually means permission denied
            if not output:
                _LOGGER.warning(
                    "Provisioning for %s returned empty output. "
                    "Ensure '%s' has appropriate execution rights.",
                    username,
                    self.username,
                )
                return (
                    False,
                    (
                        f"Provisioning failed: empty response from SSH. "
                        f"Ensure '{self.username}' has execution permission."
                    ),
                )

            return (
                False,
                "Provisioning script returned failure without specific error via SSH. Check router logs (logread).",
            )
        except Exception as err:
            _LOGGER.exception("Failed to provision user %s via SSH: %s", username, err)
            return False, str(err)

    async def connect(self) -> bool:
        """Reuse a live connection and serialize reconnects with command execution."""
        async with self._connection_lock:
            try:
                return await self._connect_locked()
            except BaseException as err:
                if isinstance(err, Exception):
                    self._last_connect_error = err
                await self._disconnect_locked()
                raise

    async def _connect_locked(self) -> bool:
        if self._client is not None:
            transport = self._client.get_transport()
            if transport and transport.is_active() and transport.is_authenticated():
                self._connected = True
                return True
        await self._disconnect_locked()
        return await self._connect()

    async def _connect(self) -> bool:
        """Connect via SSH."""
        pinned_data: dict[str, Any] = {}
        store: storage.Store | None = None
        if self.hass:
            store = storage.Store(self.hass, version=1, key="openwrt_ssh_host_keys")
            try:
                loaded = await store.async_load()
                if isinstance(loaded, dict):
                    pinned_data = loaded
            except Exception as err:
                _LOGGER.debug("_connect failed: %s", err or type(err).__name__)

        new_keys: dict[str, str] = {}
        host_id = f"{self.host}:{self.port}"
        expected_keys = pinned_data.get(host_id, {})

        def _connect() -> None:
            import io

            client = paramiko.SSHClient()
            try:
                client.load_system_host_keys()

                class PinningHostKeyPolicy(paramiko.MissingHostKeyPolicy):
                    def missing_host_key(
                        self, client_: Any, hostname: str, key: Any
                    ) -> None:
                        key_type = key.get_name()
                        key_b64 = key.get_base64()

                        if not expected_keys:
                            new_keys[key_type] = key_b64
                            client_.get_host_keys().add(hostname, key_type, key)
                            return

                        if key_type in expected_keys:
                            if expected_keys[key_type] == key_b64:
                                client_.get_host_keys().add(hostname, key_type, key)
                                return
                            raise paramiko.SSHException(
                                f"SSH host key mismatch for {hostname}! Expected pinned key for {key_type}, but received a different key. Possible security intercept."
                            )

                        raise paramiko.SSHException(
                            f"SSH host key mismatch for {hostname}! Host key algorithm {key_type} not in pinned keys."
                        )

                client.set_missing_host_key_policy(PinningHostKeyPolicy())

                connect_kwargs: dict[str, Any] = {
                    "hostname": self.host,
                    "port": self.port,
                    "username": self.username,
                    # Bounds the key exchange (paramiko gives the login 30 s
                    # of its own). The TCP connection below has a shorter limit.
                    "timeout": 10,
                    "allow_agent": False,
                    "look_for_keys": False,
                }

                if self._ssh_key:
                    key_file = io.StringIO(self._ssh_key)
                    try:
                        pkey = paramiko.RSAKey.from_private_key(key_file)
                    except Exception:
                        key_file.seek(0)
                        try:
                            pkey = paramiko.Ed25519Key.from_private_key(key_file)
                        except Exception:
                            key_file.seek(0)
                            pkey = paramiko.ECDSAKey.from_private_key(key_file)
                    connect_kwargs["pkey"] = pkey
                else:
                    connect_kwargs["password"] = self.password

                try:
                    connect_kwargs["sock"] = socket.create_connection(
                        (self.host, self.port), CONNECT_TIMEOUT
                    )
                    client.connect(**connect_kwargs)
                except paramiko.AuthenticationException as err:
                    msg = f"SSH auth failed for {self.username}@{self.host}. Check credentials/key."
                    raise SshAuthError(
                        msg,
                    ) from err
                except TimeoutError as err:
                    msg = f"SSH connection timed out for {self.host}"
                    raise SshTimeoutError(
                        msg,
                    ) from err
                except (OSError, paramiko.SSHException) as err:
                    err_str = str(err).lower()
                    if "connection refused" in err_str:
                        msg = f"SSH connection refused on {self.host}:{self.port}. Is SSH enabled?"
                        raise SshConnectionError(
                            msg,
                        ) from err
                    if "no route to host" in err_str:
                        msg = f"Host {self.host} is unreachable."
                        raise SshConnectionError(
                            msg,
                        ) from err
                    msg = f"SSH connection failed: {err}"
                    raise SshError(msg) from err
                except Exception as err:
                    msg = f"SSH connection failed: {err}"
                    raise SshError(msg) from err

                transport = client.get_transport()
                if transport:
                    transport.set_keepalive(30)

                self._client = client
            except BaseException:
                client.close()
                raise

        try:
            await self._run_executor(_connect)
            self._connected = True
            _LOGGER.debug("SSH connected to %s", self.host)
            if new_keys and store:
                pinned_data[host_id] = new_keys
                try:
                    await store.async_save(pinned_data)
                except Exception as err:
                    _LOGGER.debug("Failed to save pinned SSH host key: %s", err)
            return True
        except (
            SshError,
            SshAuthError,
        ):
            raise
        except Exception as err:
            msg = f"SSH connection error: {err}"
            raise SshError(msg) from err

    async def disconnect(self) -> None:
        """Close the connection after any in-flight SSH operation."""
        async with self._connection_lock:
            await self._disconnect_locked()

    async def _disconnect_locked(self) -> None:
        client, self._client = self._client, None
        self._connected = False
        if client is not None:
            await self._run_executor(client.close)
