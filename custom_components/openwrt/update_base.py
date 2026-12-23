"""Reusable Home Assistant UpdateEntity & GitHub Release helpers.
# mypy: ignore-errors

Built on ``faserf_update_core`` (vendored as ``.faserf_update`` inside HA custom
integrations, or imported directly when running inside ``repo-template``).
"""

from __future__ import annotations

import json
import logging
import shutil
import tempfile
from pathlib import Path
from typing import Any

import aiohttp

try:
    from .faserf_update import (  # type: ignore[import-not-found]
        AiohttpTransport,
        Channel,
        CheckResult,
        ReleaseInfo,
        UpdateCacheStore,
        UpdateChecker,
        async_download_verified,
        atomic_swap_dir,
        clamp_latest,
        extract_release_summary,
        extract_zip_safe,
        is_newer,
        normalize_version,
        rollback_dir_swap,
    )
except ImportError:
    from faserf_update_core import (
        AiohttpTransport,
        Channel,
        CheckResult,
        ReleaseInfo,
        UpdateCacheStore,
        UpdateChecker,
        async_download_verified,
        atomic_swap_dir,
        clamp_latest,
        extract_release_summary,
        extract_zip_safe,
        is_newer,
        normalize_version,
        rollback_dir_swap,
    )

_LOGGER = logging.getLogger(__name__)

DEFAULT_TTL_SECONDS = 86400
DEFAULT_MANUAL_COOLDOWN_SECONDS = 900


def version_is_newer(
    latest_version: str | None,
    installed_version: str | None,
    *,
    has_update_hint: bool | None = None,
) -> bool:
    """Compare latest_version against installed_version (no-downgrade clamp)."""
    if has_update_hint is False:
        return False
    if not latest_version or not installed_version:
        return bool(has_update_hint)
    if is_newer(latest_version, installed_version):
        return True
    if has_update_hint is not None:
        return has_update_hint
    return False


def clamp_latest_version(
    latest_version: str | None,
    installed_version: str | None,
    *,
    has_update_hint: bool | None = None,
) -> str | None:
    """Return installed_version if installed >= latest, preventing downgrade UI."""
    if has_update_hint is False:
        return installed_version
    if has_update_hint is True and latest_version:
        return latest_version
    return clamp_latest(latest_version, installed_version)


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


def format_aggregated_release_notes(
    between: list[ReleaseInfo],
    *,
    title: str = "",
    installed_version: str | None = None,
    latest_version: str | None = None,
    release_url: str | None = None,
) -> str | None:
    """Render aggregated multi-release markdown for HA native release_notes()."""
    if not between:
        return format_fallback_release_notes(
            title, installed_version, latest_version, release_url
        )
    sections: list[str] = []
    for rel in between:
        heading = f"## {rel.tag_name}"
        if rel.published_at:
            heading += f" ({rel.published_at[:10]})"
        body = rel.body.strip() or (
            f"[Release notes]({rel.html_url})" if rel.html_url else ""
        )
        sections.append(f"{heading}\n\n{body}".strip())
    return "\n\n---\n\n".join(sections)


class GitHubReleaseCache:
    """Backwards-compatible facade backed by persisted UpdateCacheStore."""

    def __init__(
        self,
        cache_path: str | Path | None = None,
        *,
        latest_version: str | None = None,
        release_url: str | None = None,
        release_notes: str | None = None,
        release_summary: str | None = None,
        etag: str | None = None,
        fetched_at: float = 0.0,
        rate_limited_until: float = 0.0,
    ) -> None:
        self.store = UpdateCacheStore(cache_path)
        self.latest_version = latest_version
        self.release_url = release_url
        self.release_notes = release_notes
        self.release_summary = release_summary
        self.etag = etag
        self.fetched_at = fetched_at
        self.rate_limited_until = rate_limited_until
        self.last_result: CheckResult | None = None

    def should_fetch(self, ttl_seconds: int = DEFAULT_TTL_SECONDS) -> bool:
        import time

        now = time.time()
        if now < self.rate_limited_until:
            return False
        if self.fetched_at <= 0:
            return True
        return (now - self.fetched_at) >= ttl_seconds


async def async_fetch_github_release(
    session: aiohttp.ClientSession,
    owner_repo: str,
    cache: GitHubReleaseCache,
    *,
    installed_version: str = "",
    channel: Channel = "stable",
    force: bool = False,
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
    timeout_seconds: int = 10,
    user_agent: str = "HomeAssistant-FaserF-Integration",
    require_asset: bool = False,
    exact_asset: str | None = None,
    skip_version: str | None = None,
) -> GitHubReleaseCache:
    """Check GitHub releases with ETag, persisted cache, backoff, and fallbacks."""
    checker = UpdateChecker(
        AiohttpTransport(session),
        cache.store,
        app_name=user_agent,
        ttl_seconds=float(ttl_seconds),
        manual_cooldown_seconds=float(DEFAULT_MANUAL_COOLDOWN_SECONDS),
        timeout_seconds=float(timeout_seconds),
    )
    result = await checker.check(
        owner_repo,
        installed_version=installed_version,
        channel=channel,
        force=force,
        require_asset=require_asset,
        exact_asset=exact_asset,
        skip_version=skip_version,
    )
    cache.last_result = result
    cache.fetched_at = result.checked_at
    cache.rate_limited_until = result.next_allowed_at
    entry = cache.store.get(owner_repo)
    cache.etag = entry.etag or None
    if result.target is not None:
        cache.latest_version = result.target.tag_name
        cache.release_url = result.target.html_url
        cache.release_notes = format_aggregated_release_notes(
            result.between,
            title=owner_repo,
            installed_version=installed_version,
            latest_version=result.target.tag_name,
            release_url=result.target.html_url,
        )
        cache.release_summary = extract_release_summary(result.target.body)
    return cache


def _find_extracted_component(stage_root: Path, domain: str) -> Path:
    direct = stage_root / "custom_components" / domain
    if (direct / "manifest.json").is_file():
        return direct
    nested = stage_root / domain
    if (nested / "manifest.json").is_file():
        return nested
    if (stage_root / "manifest.json").is_file():
        return stage_root
    raise ValueError(
        f"Release archive does not contain custom_components/{domain}/manifest.json"
    )


def _install_zip_sync(
    zip_path: Path,
    *,
    config_dir: Path,
    domain: str,
    expected_version: str | None = None,
) -> Path:
    """Validate and atomically swap custom_components/<domain> (run in executor)."""
    work_root = config_dir / ".faserf_update" / domain
    work_root.mkdir(parents=True, exist_ok=True)
    stage_dir = Path(tempfile.mkdtemp(prefix="stage-", dir=work_root))
    rollback_dir = work_root / "rollback"
    target_dir = config_dir / "custom_components" / domain
    try:
        extract_zip_safe(zip_path, stage_dir)
        comp_src = _find_extracted_component(stage_dir, domain)
        manifest = json.loads((comp_src / "manifest.json").read_text(encoding="utf-8"))
        if manifest.get("domain") != domain:
            raise ValueError(
                f"Manifest domain mismatch: expected {domain}, got {manifest.get('domain')}"
            )
        manifest_ver = str(manifest.get("version") or "")
        if expected_version and normalize_version(manifest_ver) != normalize_version(
            expected_version
        ):
            raise ValueError(
                f"Manifest version mismatch: expected {expected_version}, got {manifest_ver}"
            )
        atomic_swap_dir(target_dir, comp_src, rollback_dir)
        return rollback_dir
    finally:
        shutil.rmtree(stage_dir, ignore_errors=True)


async def async_install_integration_release(
    hass: Any,
    session: aiohttp.ClientSession,
    *,
    owner_repo: str,
    domain: str,
    result: CheckResult,
    on_progress: Any | None = None,
) -> Path:
    """Download, verify SHA-256, atomically swap integration, and raise repair issue."""
    if not result.asset or not result.asset.browser_download_url:
        raise ValueError(f"No downloadable release asset available for {owner_repo}")
    if not result.sha256:
        raise ValueError(f"Refusing unsigned/unhashed install for {owner_repo}")

    config_dir = Path(hass.config.config_dir)
    work_root = config_dir / ".faserf_update" / domain
    work_root.mkdir(parents=True, exist_ok=True)
    zip_path = work_root / result.asset.name
    try:
        await async_download_verified(
            session,
            result.asset.browser_download_url,
            zip_path,
            expected_sha256=result.sha256,
            expected_size=result.asset.size,
            on_progress=on_progress,
        )
        target_ver = result.target.tag_name if result.target else None
        rollback_dir: Path = await hass.async_add_executor_job(
            lambda: _install_zip_sync(
                zip_path,
                config_dir=config_dir,
                domain=domain,
                expected_version=target_ver,
            )
        )
        _create_restart_repair_issue(hass, domain, target_ver or "latest")
        return rollback_dir
    finally:
        zip_path.unlink(missing_ok=True)


def rollback_integration_install(config_dir: Path, domain: str) -> bool:
    """Roll back the last self-update swap for domain."""
    return rollback_dir_swap(
        config_dir / "custom_components" / domain,
        config_dir / ".faserf_update" / domain / "rollback",
    )


def _create_restart_repair_issue(hass: Any, domain: str, version: str) -> None:
    try:
        from homeassistant.helpers import issue_registry as ir

        ir.async_create_issue(
            hass,
            domain,
            f"restart_required_{domain}",
            is_fixable=True,
            severity=ir.IssueSeverity.WARNING,
            translation_key="restart_required",
            translation_placeholders={"domain": domain, "version": version},
        )
    except Exception as exc:  # noqa: BLE001
        _LOGGER.debug("Could not register restart repair issue for %s: %s", domain, exc)


class FaserFUpdateEntityMixin:
    """Mixin for Home Assistant UpdateEntity providing consistent version comparison & notes."""

    def version_is_newer(self, latest_version: str, installed_version: str) -> bool:
        """Return True if latest_version is newer than installed_version."""
        hint = getattr(self, "_update_available_hint", None)
        return version_is_newer(
            latest_version,
            installed_version,
            has_update_hint=hint if isinstance(hint, bool) else None,
        )


__all__ = [
    "DEFAULT_MANUAL_COOLDOWN_SECONDS",
    "DEFAULT_TTL_SECONDS",
    "FaserFUpdateEntityMixin",
    "GitHubReleaseCache",
    "async_fetch_github_release",
    "async_install_integration_release",
    "clamp_latest_version",
    "extract_release_summary",
    "format_aggregated_release_notes",
    "format_fallback_release_notes",
    "normalize_version",
    "rollback_integration_install",
    "version_is_newer",
]
