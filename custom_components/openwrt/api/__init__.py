"""OpenWrt API clients."""

from __future__ import annotations

from .base import OpenWrtClient
from .luci_rpc import LuciRpcAuthError, LuciRpcClient
from .ssh import SshAuthError, SshClient
from .ubus import UbusAuthError, UbusClient

# The router rejected the login
AUTH_ERRORS = (UbusAuthError, LuciRpcAuthError, SshAuthError)

__all__ = ["AUTH_ERRORS", "LuciRpcClient", "OpenWrtClient", "SshClient", "UbusClient"]
