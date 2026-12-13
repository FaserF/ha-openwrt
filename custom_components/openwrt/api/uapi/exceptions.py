"""Exceptions for OpenWrt uapi REST API client."""

from __future__ import annotations


class UapiError(Exception):
    """Base exception for uapi errors."""


class UapiAuthError(UapiError):
    """Authentication or token error (401)."""


class UapiPermissionError(UapiError):
    """Insufficient token scope (403)."""


class UapiConnectionError(UapiError):
    """Connection error."""


class UapiTimeoutError(UapiError):
    """Request timeout error."""


class UapiSslError(UapiError):
    """SSL/TLS verification error."""


class UapiNotFoundError(UapiError):
    """Endpoint or resource not found (404)."""
