"""Connection test error mapping for OpenWrt config flows."""

from __future__ import annotations

import logging

from ..api.luci_rpc import (
    LuciRpcAuthError,
    LuciRpcConnectionError,
    LuciRpcError,
    LuciRpcPackageMissingError,
    LuciRpcSslError,
    LuciRpcTimeoutError,
)
from ..api.ssh import (
    SshAuthError,
    SshConnectionError,
    SshError,
    SshKeyError,
    SshTimeoutError,
)
from ..api.uapi import (
    UapiAuthError,
    UapiConnectionError,
    UapiError,
    UapiPermissionError,
    UapiSslError,
    UapiTimeoutError,
)
from ..api.ubus import (
    UbusAuthError,
    UbusConnectionError,
    UbusError,
    UbusPackageMissingError,
    UbusPermissionError,
    UbusSslError,
    UbusTimeoutError,
)

_LOGGER = logging.getLogger(__name__)

AUTH_ERRORS = (
    UbusAuthError,
    LuciRpcAuthError,
    SshAuthError,
    SshKeyError,
    UapiAuthError,
)


def map_test_error(err: Exception, username: str | None) -> str:
    """Map connection exceptions to translation keys."""
    if isinstance(err, AUTH_ERRORS):
        _LOGGER.warning("Authentication failed: %s", err)
        return "invalid_auth"
    if isinstance(
        err,
        (
            UbusTimeoutError,
            LuciRpcTimeoutError,
            SshTimeoutError,
            UapiTimeoutError,
            TimeoutError,
        ),
    ):
        _LOGGER.warning("Timeout during test: %s", err)
        return "timeout"
    if isinstance(
        err,
        (
            UbusConnectionError,
            LuciRpcConnectionError,
            SshConnectionError,
            UapiConnectionError,
            UbusError,
            LuciRpcError,
            SshError,
            UapiError,
        ),
    ):
        err_str = str(err).lower()
        if (
            "connection refused" in err_str
            or "connect call failed" in err_str
            or "1225" in err_str
        ):
            _LOGGER.error(
                "Connection refused during setup for user %s. The router's service (uhttpd/nginx or SSH) may be offline/crashed, or firewall rules are blocking the connection.",
                username,
            )
        elif "404" in err_str or "not found" in err_str:
            _LOGGER.error(
                "API endpoint not found (HTTP 404) during setup. The required package (uhttpd-mod-ubus or luci-mod-rpc) is likely missing on the router.",
            )
        else:
            _LOGGER.warning("Connection/API error during test: %s", err)
        return "cannot_connect"
    if isinstance(err, (UbusSslError, LuciRpcSslError, UapiSslError)):
        _LOGGER.warning("SSL error: %s", err)
        return "ssl_error"
    if isinstance(err, (UbusPackageMissingError, LuciRpcPackageMissingError)):
        _LOGGER.warning("Package missing: %s", err)
        return "package_missing"
    if isinstance(err, (UbusPermissionError, UapiPermissionError)):
        _LOGGER.warning("Permission error: %s", err)
        return "permission_error"

    _LOGGER.exception(
        "Unexpected error during connection test for %s: %s", username, err
    )
    return "unknown"
