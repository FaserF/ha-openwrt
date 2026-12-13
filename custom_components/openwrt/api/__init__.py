"""OpenWrt API clients."""

from __future__ import annotations

from .base import OpenWrtClient
from .luci_rpc import LuciRpcAuthError, LuciRpcClient
from .ssh import SshAuthError, SshClient
from .uapi import UapiAuthError, UapiClient
from .ubus import UbusAuthError, UbusClient

# The router rejected the login
AUTH_ERRORS = (UbusAuthError, LuciRpcAuthError, SshAuthError, UapiAuthError)

__all__ = [
    "AUTH_ERRORS",
    "LuciRpcClient",
    "OpenWrtClient",
    "SshClient",
    "UapiClient",
    "UbusClient",
]
