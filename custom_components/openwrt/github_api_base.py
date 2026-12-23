# mypy: ignore-errors
"""Centralized GitHub API helper for Home Assistant integrations.

Precedence: local entry github_token -> HA Sentinel in-process proxy -> anonymous.
"""

from __future__ import annotations

import json
import logging
from typing import Any

try:
    from .faserf_update import (  # type: ignore[import-not-found]
        AiohttpTransport,
        GitHubApiClient,
        GitHubResponse,
        SentinelProxyFn,
    )
except ImportError:
    from faserf_update_core import (
        AiohttpTransport,
        GitHubApiClient,
        GitHubResponse,
        SentinelProxyFn,
    )

_LOGGER = logging.getLogger(__name__)
CONF_GITHUB_TOKEN = "github_token"
SENTINEL_GITHUB_PROVIDER_KEY = "ha_sentinel_github_provider"


def get_entry_github_token(entry: Any) -> str | None:
    """Return configured optional github_token from entry options or data."""
    if entry is None:
        return None
    opts = getattr(entry, "options", None) or {}
    data = getattr(entry, "data", None) or {}
    raw = opts.get(CONF_GITHUB_TOKEN)
    if raw is None or not str(raw).strip():
        raw = data.get(CONF_GITHUB_TOKEN)
    cleaned = str(raw or "").strip()
    return cleaned or None


def get_sentinel_github_provider(hass: Any) -> Any | None:
    """Return active HA Sentinel GitHub provider if sharing & auth are enabled."""
    if hass is None:
        return None
    hass_data = getattr(hass, "data", None)
    if not isinstance(hass_data, dict):
        return None
    provider = hass_data.get(SENTINEL_GITHUB_PROVIDER_KEY)
    if provider is None:
        return None
    try:
        if not provider.is_sharing_enabled() or not provider.is_authenticated():
            return None
    except (AttributeError, RuntimeError, TypeError):
        return None
    return provider


def get_github_auth_status(hass: Any, entry: Any = None) -> dict[str, Any]:
    """Return effective GitHub API authentication status without exposing secrets."""
    has_local = get_entry_github_token(entry) is not None
    sentinel_available = get_sentinel_github_provider(hass) is not None
    if has_local:
        source = "local_token"
    elif sentinel_available:
        source = "ha_sentinel"
    else:
        source = "anonymous"
    return {
        "source": source,
        "has_local_token": has_local,
        "sentinel_available": sentinel_available,
    }


def make_sentinel_proxy_fn(hass: Any) -> SentinelProxyFn | None:
    """Wrap HA Sentinel's in-process provider into a faserf_update_core callback."""
    if get_sentinel_github_provider(hass) is None:
        return None

    async def _proxy(path: str, headers: dict[str, str]) -> GitHubResponse | None:
        provider = get_sentinel_github_provider(hass)
        if provider is None:
            return None
        res = await provider.async_request(path, headers=headers)
        body_text = (
            res.body.decode("utf-8", errors="replace")
            if isinstance(res.body, (bytes, bytearray))
            else str(res.body or "")
        )
        return GitHubResponse(
            status=int(res.status),
            text=body_text,
            headers={str(k).lower(): str(v) for k, v in (res.headers or {}).items()},
            auth_source=str(getattr(res, "auth_source", "ha_sentinel")),
        )

    return _proxy


async def async_github_api_get(
    hass: Any,
    path: str,
    *,
    entry: Any = None,
    github_token: str | None = None,
    etag: str = "",
    headers: dict[str, str] | None = None,
    timeout: float = 15.0,
    session: Any = None,
) -> GitHubResponse | None:
    """Perform a read-only GitHub API GET via local token -> HA Sentinel -> anonymous."""
    if session is None:
        from homeassistant.helpers.aiohttp_client import async_get_clientsession

        session = async_get_clientsession(hass)
    token = (github_token or "").strip() or get_entry_github_token(entry)
    client = GitHubApiClient(
        AiohttpTransport(session),
        github_token=token,
        sentinel_proxy=make_sentinel_proxy_fn(hass),
        user_agent="HomeAssistant-FaserF-Integration",
        timeout_seconds=timeout,
    )
    return await client.get(path, etag=etag, extra_headers=headers)


async def async_github_api_get_json(
    hass: Any,
    path: str,
    *,
    entry: Any = None,
    github_token: str | None = None,
    etag: str = "",
    headers: dict[str, str] | None = None,
    timeout: float = 15.0,
    session: Any = None,
) -> tuple[int, Any, dict[str, str]]:
    """Fetch JSON from GitHub API and return (status, parsed_json_or_none, headers)."""
    resp = await async_github_api_get(
        hass,
        path,
        entry=entry,
        github_token=github_token,
        etag=etag,
        headers=headers,
        timeout=timeout,
        session=session,
    )
    if resp is None:
        return 0, None, {}
    data: Any = None
    if resp.status == 200 and resp.text:
        try:
            data = json.loads(resp.text)
        except ValueError as exc:
            _LOGGER.debug("Invalid GitHub JSON for %s: %s", path, exc)
    out_headers = dict(resp.headers)
    out_headers["x-faserf-auth-source"] = resp.auth_source
    return resp.status, data, out_headers


__all__ = [
    "CONF_GITHUB_TOKEN",
    "SENTINEL_GITHUB_PROVIDER_KEY",
    "async_github_api_get",
    "async_github_api_get_json",
    "get_entry_github_token",
    "get_github_auth_status",
    "get_sentinel_github_provider",
    "make_sentinel_proxy_fn",
]
