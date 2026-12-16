"""Reusable Home Assistant UpdateEntity & GitHub Release helpers.

Supports CalVer (YYYY.MM.P), SemVer (M.m.p), pre-releases (beta/b0/rc/alpha/-dev0),
v-prefixed tags, mutable branch tags (master/main/latest/dev), and ETag-cached
GitHub Releases API fetching with rate-limit backoff.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from typing import Any

import aiohttp

try:
    from awesomeversion import AwesomeVersion
except ImportError:  # pragma: no cover - fallback for minimal test envs
    AwesomeVersion = None  # type: ignore[assignment,misc]

_LOGGER = logging.getLogger(__name__)

MUTABLE_BRANCH_TAGS: frozenset[str] = frozenset(
    {"master", "main", "latest", "dev", "edge", "nightly", "snapshot", "canary"}
)
_VARIANT_SUFFIX_RE = re.compile(r"-(alpine|slim|bookworm|bullseye|jammy|noble)$", re.I)
_BRACKET_META_RE = re.compile(r"\s*[\(\[].*?[\)\]]")
_VER_SPLIT_RE = re.compile(
    r"^([0-9]+(?:\.[0-9]+)*)(?:[-.]?(alpha|a|beta|b|rc|dev|post)([0-9]*))?", re.I
)
_STAGE_RANK = {
    "dev": 0,
    "alpha": 1,
    "a": 1,
    "beta": 2,
    "b": 2,
    "rc": 3,
    "": 4,
    "post": 5,
}


def _fallback_version_key(ver: str) -> tuple[tuple[int, ...], int, int] | None:
    """Parse dotted numeric versions + pre-release tags when AwesomeVersion is absent."""
    m = _VER_SPLIT_RE.match(ver)
    if not m:
        return None
    nums = tuple(int(p) for p in m.group(1).split("."))
    stage = (m.group(2) or "").lower()
    stage_num = int(m.group(3) or 0) if m.group(3) else 0
    return (nums, _STAGE_RANK.get(stage, 4), stage_num)


@dataclass(slots=True)
class GitHubReleaseCache:
    """In-memory cache for GitHub release metadata & ETag/rate-limit state."""

    latest_version: str | None = None
    release_url: str | None = None
    release_notes: str | None = None
    release_summary: str | None = None
    etag: str | None = None
    fetched_at: float = 0.0
    rate_limited_until: float = 0.0

    def should_fetch(self, ttl_seconds: int = 3600) -> bool:
        """Return True if cache is expired and not rate-limited."""
        now = time.monotonic()
        if now < self.rate_limited_until:
            return False
        if self.fetched_at <= 0:
            return True
        return (now - self.fetched_at) >= ttl_seconds


def normalize_version(version: str | None) -> str:
    """Normalize a version string for comparison across CalVer/SemVer/dev/beta."""
    if not version:
        return ""
    cleaned = _BRACKET_META_RE.sub("", str(version)).strip()
    cleaned = cleaned.lstrip("vV")
    return _VARIANT_SUFFIX_RE.sub("", cleaned).strip()


def extract_release_summary(body: str | None, max_len: int = 255) -> str | None:
    """Extract first markdown paragraph as a concise release_summary."""
    if not body or not isinstance(body, str):
        return None
    first_para = body.split("\n\n")[0].strip()
    if not first_para:
        return None
    if len(first_para) > max_len:
        return first_para[: max_len - 3] + "..."
    return first_para


def version_is_newer(
    latest_version: str | None,
    installed_version: str | None,
    *,
    has_update_hint: bool | None = None,
) -> bool:
    """Compare latest_version against installed_version across all version schemes.

    Handles YYYY.MM.P, M.m.p, beta/rc/alpha/-dev0, v-prefixes, and mutable branch
    tags (e.g. 'master' vs '24f73097').
    """
    if has_update_hint is False:
        return False
    if not latest_version or not installed_version:
        return bool(has_update_hint)

    norm_latest = normalize_version(latest_version)
    norm_installed = normalize_version(installed_version)
    if not norm_latest or not norm_installed:
        return bool(has_update_hint)
    if norm_latest.lower() == norm_installed.lower():
        return bool(has_update_hint)

    if norm_latest.lower() in MUTABLE_BRANCH_TAGS or latest_version.endswith(
        " (update available)"
    ):
        return True if has_update_hint is None else has_update_hint

    if AwesomeVersion is not None:
        try:
            av_latest = AwesomeVersion(norm_latest)
            av_installed = AwesomeVersion(norm_installed)
            if av_latest.valid and av_installed.valid:
                return bool(av_latest > av_installed)
        except Exception:  # noqa: BLE001
            pass
    else:
        key_latest = _fallback_version_key(norm_latest)
        key_installed = _fallback_version_key(norm_installed)
        if key_latest is not None and key_installed is not None:
            return key_latest > key_installed

    if has_update_hint is not None:
        return has_update_hint
    return norm_latest != norm_installed


def clamp_latest_version(
    latest_version: str | None,
    installed_version: str | None,
    *,
    has_update_hint: bool | None = None,
) -> str | None:
    """Return installed_version if installed >= latest, preventing downgrade UI."""
    if not latest_version:
        return installed_version
    if installed_version and not version_is_newer(
        latest_version, installed_version, has_update_hint=has_update_hint
    ):
        return installed_version
    return latest_version


def format_fallback_release_notes(
    title: str,
    installed_version: str | None,
    latest_version: str | None,
    release_url: str | None,
) -> str | None:
    """Generate clean markdown release notes when GitHub release body is unavailable."""
    if not release_url:
        return None
    inst = installed_version or "unknown"
    lat = latest_version or "unknown"
    return (
        f"### {title} `{inst}` → `{lat}`\n\n"
        f"[View Changelog / Release Notes]({release_url})"
    )


async def async_fetch_github_release(
    session: aiohttp.ClientSession,
    owner_repo: str,
    cache: GitHubReleaseCache,
    *,
    ttl_seconds: int = 3600,
    timeout_seconds: int = 10,
    user_agent: str = "HomeAssistant-FaserF-Integration",
) -> GitHubReleaseCache:
    """Fetch latest GitHub release with ETag caching and 403/429 rate-limit backoff."""
    if not cache.should_fetch(ttl_seconds):
        return cache

    url = f"https://api.github.com/repos/{owner_repo}/releases/latest"
    headers = {
        "User-Agent": user_agent,
        "Accept": "application/vnd.github.v3+json",
    }
    if cache.etag:
        headers["If-None-Match"] = cache.etag

    now = time.monotonic()
    try:
        async with session.get(
            url,
            headers=headers,
            timeout=aiohttp.ClientTimeout(total=timeout_seconds),
        ) as resp:
            headers_map = getattr(resp, "headers", None) or {}
            if resp.status == 304:
                cache.fetched_at = now
                return cache
            if resp.status in (403, 429):
                reset_hdr = headers_map.get("X-RateLimit-Reset")
                wait_sec = 3600.0
                if reset_hdr and str(reset_hdr).isdigit():
                    wait_sec = max(60.0, float(int(reset_hdr) - int(time.time())))
                cache.rate_limited_until = now + min(wait_sec, 7200.0)
                _LOGGER.debug(
                    "GitHub API rate limit (%s) for %s", resp.status, owner_repo
                )
                return cache
            if resp.status != 200:
                cache.fetched_at = now
                _LOGGER.debug(
                    "GitHub API returned HTTP %s for %s", resp.status, owner_repo
                )
                return cache

            data: dict[str, Any] = await resp.json()
            cache.fetched_at = now
            cache.etag = headers_map.get("ETag") or cache.etag
            if tag := data.get("tag_name"):
                cache.latest_version = str(tag).strip()
            if html_url := data.get("html_url"):
                cache.release_url = str(html_url)
            if body := data.get("body"):
                if isinstance(body, str) and body.strip():
                    cache.release_notes = body
                    cache.release_summary = extract_release_summary(body)
    except (TimeoutError, aiohttp.ClientError) as err:
        _LOGGER.debug(
            "Network error fetching GitHub release for %s: %s", owner_repo, err
        )
    except Exception:
        _LOGGER.exception("Unexpected error fetching GitHub release for %s", owner_repo)

    return cache


class FaserFUpdateEntityMixin:
    """Mixin for Home Assistant UpdateEntity providing consistent version comparison & notes."""

    def version_is_newer(self, latest_version: str, installed_version: str) -> bool:
        """Return True if latest_version is newer than installed_version."""
        # Do NOT read self.has_update here: HA's UpdateEntity.has_update property
        # calls self.version_is_newer(), which would cause infinite recursion.
        hint = getattr(self, "_update_available_hint", None)
        return version_is_newer(
            latest_version,
            installed_version,
            has_update_hint=hint if isinstance(hint, bool) else None,
        )
