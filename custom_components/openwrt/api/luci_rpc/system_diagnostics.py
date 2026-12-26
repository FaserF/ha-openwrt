
# mypy: disable-error-code="attr-defined"
"""LuCI RPC diagnostics and reboot-check mixin."""

from __future__ import annotations

import logging

from ..base import DiagnosticResult

_LOGGER = logging.getLogger(__name__)


class LuciRpcSystemDiagnosticsMixin:
    """Diagnostics and reboot requirement helpers for LuciRpcClient."""

    async def perform_diagnostics(
        self, results: list[DiagnosticResult] | None = None
    ) -> list[DiagnosticResult]:
        """Perform LuCI RPC-specific diagnostic checks."""
        results = [] if results is None else results

        # Check connection error
        if self._last_connect_error:
            err_str = str(self._last_connect_error)
            if (
                "ConnectionRefusedError" in err_str
                or "connection refused" in err_str.lower()
                or "connect call failed" in err_str.lower()
                or "1225" in err_str
            ):
                results.append(
                    DiagnosticResult(
                        name="Router Web Server",
                        status="FAIL",
                        message="Connection refused by the router's web server.",
                        details=(
                            "The router's web server (uhttpd) is not running or is blocking the connection on port 80/443. "
                            "Please check that uhttpd/nginx is enabled and running on the router (e.g. run "
                            "'/etc/init.d/uhttpd start' over SSH)."
                        ),
                    )
                )
            elif "404" in err_str or "not found" in err_str.lower():
                results.append(
                    DiagnosticResult(
                        name="RPC Endpoint Availability",
                        status="FAIL",
                        message="API endpoint not found (HTTP 404).",
                        details=(
                            "The router returned HTTP 404 (Not Found) for the API endpoint. "
                            "This indicates that the required RPC package is not installed on the router. "
                            "Please ensure that the 'luci-mod-rpc' package is installed."
                        ),
                    )
                )

        # 1. Check Session
        if self._auth_token:
            results.append(
                DiagnosticResult(
                    name="LuCI Session",
                    status="PASS",
                    message="Session token is active.",
                    details=f"Token: {self._auth_token[:8]}...",
                )
            )
        else:
            results.append(
                DiagnosticResult(
                    name="LuCI Session",
                    status="FAIL",
                    message="No active session token.",
                )
            )

        # The checks below need a working login. Without one, each of them
        # would only wait for the unreachable router again.
        if not self._connected:
            return results

        # 2. Check for luci object
        try:
            # Try to call a simple luci method
            await self._rpc_call("luci", "getRPCDeclaration")
            results.append(
                DiagnosticResult(
                    name="LuCI RPC declaration",
                    status="PASS",
                    message="Successfully retrieved RPC declaration from 'luci' object.",
                )
            )
        except Exception as err:
            results.append(
                DiagnosticResult(
                    name="LuCI RPC declaration",
                    status="FAIL",
                    message="Failed to call 'luci' object.",
                    details=str(err),
                )
            )

        # 3. Check for logread flag support
        try:
            cmd = await self._get_logread_command(1)
            results.append(
                DiagnosticResult(
                    name="Logread Compatibility",
                    status="PASS",
                    message=f"Using command: {cmd}",
                    details=f"Detected flag: {self._logread_flag}",
                )
            )
        except Exception as err:
            results.append(
                DiagnosticResult(
                    name="Logread Compatibility",
                    status="FAIL",
                    message="Failed to detect logread capabilities.",
                    details=str(err),
                )
            )

        # 4. Get recent logs
        try:
            logs = await self.get_system_logs(20)
            if logs:
                results.append(
                    DiagnosticResult(
                        name="System Logs (Recent)",
                        status="INFO",
                        message=f"Retrieved {len(logs)} log entries.",
                        details="\n".join(logs),
                    )
                )
        except Exception as err:
            _LOGGER.debug("perform_diagnostics failed: %s", err or type(err).__name__)

        return results

    async def is_reboot_required(self) -> bool:
        """Check if reboot is required via LuCI RPC."""
        try:
            output = await self.execute_command(
                "[ -f /tmp/.reboot-needed ] || [ -f /var/run/reboot-required ] && echo 1"
            )
            return output.strip() == "1"
        except Exception:
            return False
