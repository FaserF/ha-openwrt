"""OpenWrt uapi REST API client package."""

from __future__ import annotations

from .client import UapiClient
from .exceptions import (
    UapiAuthError,
    UapiConnectionError,
    UapiError,
    UapiNotFoundError,
    UapiPermissionError,
    UapiSslError,
    UapiTimeoutError,
)

__all__ = [
    "UapiAuthError",
    "UapiClient",
    "UapiConnectionError",
    "UapiError",
    "UapiNotFoundError",
    "UapiPermissionError",
    "UapiSslError",
    "UapiTimeoutError",
]
