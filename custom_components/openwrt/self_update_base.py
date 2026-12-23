"""Reusable Home Assistant native self-update entity for FaserF integrations.
# mypy: ignore-errors

Built on ``update_base`` and ``faserf_update_core`` (vendored as ``.faserf_update``
inside HA custom integrations, or imported directly when running in ``repo-template``).
"""

from __future__ import annotations

import json
import logging
import re
from datetime import timedelta
from pathlib import Path
from typing import Any

_LOGGER = logging.getLogger(__name__)

DEFAULT_CHECK_INTERVAL = timedelta(hours=24)
_GITHUB_REPO_RE = re.compile(r"github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)")

RESTART_REQUIRED_TRANSLATIONS: dict[str, dict[str, Any]] = {
    "en": {
        "issues": {
            "restart_required": {
                "title": "Restart required to finish updating {domain}",
                "fix_flow": {
                    "step": {
                        "confirm": {
                            "title": "Restart Home Assistant",
                            "description": (
                                "{domain} was updated to {version}. "
                                "Confirm to restart Home Assistant now and load the new version."
                            ),
                        }
                    }
                },
            }
        }
    },
    "de": {
        "issues": {
            "restart_required": {
                "title": "Neustart erforderlich für Update von {domain}",
                "fix_flow": {
                    "step": {
                        "confirm": {
                            "title": "Home Assistant neu starten",
                            "description": (
                                "{domain} wurde auf {version} aktualisiert. "
                                "Bestätige, um Home Assistant jetzt neu zu starten."
                            ),
                        }
                    }
                },
            }
        }
    },
}

try:
    from .faserf_update import ProgressEvent  # type: ignore[import-not-found]
    from .update_base import (  # type: ignore[import-not-found]
        DEFAULT_TTL_SECONDS,
        GitHubReleaseCache,
        async_fetch_github_release,
        async_install_integration_release,
        format_aggregated_release_notes,
        version_is_newer,
    )
except ImportError:
    from faserf_ha_templates.update_base import (
        DEFAULT_TTL_SECONDS,
        GitHubReleaseCache,
        async_fetch_github_release,
        async_install_integration_release,
        format_aggregated_release_notes,
        version_is_newer,
    )

    # isort: split
    from faserf_update_core import ProgressEvent

try:
    from homeassistant.components.update import UpdateEntity, UpdateEntityFeature
    from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
    from homeassistant.helpers.aiohttp_client import async_get_clientsession
    from homeassistant.helpers.event import async_track_time_interval
except ImportError:  # pragma: no cover - minimal non-HA test envs
    EVENT_HOMEASSISTANT_STARTED = "homeassistant_started"
    async_get_clientsession = None  # type: ignore[assignment]
    async_track_time_interval = None  # type: ignore[assignment]

    class UpdateEntityFeature:  # type: ignore[no-redef]
        INSTALL = 1
        RELEASE_NOTES = 16
        PROGRESS = 8

    class UpdateEntity:  # type: ignore[no-redef]
        _attr_has_entity_name = True
        _attr_in_progress: bool | int = False
        _attr_installed_version: str | None = None
        _attr_latest_version: str | None = None
        _attr_release_url: str | None = None
        _attr_release_summary: str | None = None
        _attr_supported_features: int = 0
        _attr_unique_id: str | None = None
        _attr_name: str | None = None
        hass: Any = None

        def async_write_ha_state(self) -> None:
            return None


def derive_owner_repo_from_manifest(manifest: dict[str, Any]) -> str | None:
    """Extract GitHub owner/repo from manifest documentation or issue_tracker."""
    for key in ("documentation", "issue_tracker"):
        raw = str(manifest.get(key) or "")
        match = _GITHUB_REPO_RE.search(raw)
        if match:
            slug = match.group(1).rstrip("/")
            if slug.endswith(".git"):
                slug = slug[:-4]
            if "/" in slug:
                return slug
    return None


def load_component_manifest(component_dir: Path | None = None) -> dict[str, Any]:
    """Read manifest.json sitting beside this module (or inside component_dir)."""
    target_dir = component_dir or Path(__file__).resolve().parent
    manifest_path = target_dir / "manifest.json"
    if not manifest_path.is_file():
        return {}
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError) as exc:
        _LOGGER.debug("Failed to read %s: %s", manifest_path, exc)
        return {}


class FaserFIntegrationSelfUpdateEntity(UpdateEntity):
    """Native Home Assistant UpdateEntity that self-updates a custom integration."""

    _attr_has_entity_name = True
    _attr_supported_features = (
        UpdateEntityFeature.INSTALL
        | UpdateEntityFeature.PROGRESS
        | UpdateEntityFeature.RELEASE_NOTES
    )

    def __init__(
        self,
        hass: Any,
        entry: Any,
        *,
        owner_repo: str | None = None,
        component_dir: Path | None = None,
    ) -> None:
        self.hass = hass
        self._entry = entry
        self._manifest = load_component_manifest(component_dir)
        self._domain = str(
            self._manifest.get("domain") or getattr(entry, "domain", "integration")
        )
        self._owner_repo = (
            owner_repo or derive_owner_repo_from_manifest(self._manifest) or ""
        )
        self._asset_name = f"{self._domain}.zip"
        self._installed = str(self._manifest.get("version") or "0.0.0")
        self._attr_installed_version = self._installed
        self._attr_latest_version = self._installed
        self._attr_unique_id = f"{self._domain}_self_update"
        self._attr_name = f"{self._manifest.get('name') or self._domain} Update"
        cache_path = hass.config.path(".faserf_update", f"{self._domain}-cache.json")
        self._cache = GitHubReleaseCache(cache_path)
        self._unsub_interval: Any = None
        self._unsub_start: Any = None

    @property
    def _channel(self) -> str:
        opts = getattr(self._entry, "options", None) or {}
        raw = str(opts.get("update_channel") or "stable").lower()
        return raw if raw in ("stable", "beta", "dev") else "stable"

    def version_is_newer(self, latest_version: str, installed_version: str) -> bool:
        """Prevent downgrades using unified SemVer precedence."""
        return version_is_newer(latest_version, installed_version)

    def release_notes(self) -> str | None:
        """Return aggregated markdown release notes between installed and target."""
        res = self._cache.last_result
        if res is not None and res.between:
            return format_aggregated_release_notes(
                res.between,
                title=self._owner_repo or self._domain,
                installed_version=self._installed,
                latest_version=self._attr_latest_version,
                release_url=self._attr_release_url,
            )
        return self._cache.release_notes

    async def async_added_to_hass(self) -> None:
        if async_track_time_interval is not None:
            self._unsub_interval = async_track_time_interval(
                self.hass,
                self._async_refresh_callback,
                DEFAULT_CHECK_INTERVAL,
            )
        if getattr(self.hass, "is_running", False):
            await self.async_update()
        elif hasattr(self.hass, "bus"):
            self._unsub_start = self.hass.bus.async_listen_once(
                EVENT_HOMEASSISTANT_STARTED,
                self._async_refresh_callback,
            )

    async def async_will_remove_from_hass(self) -> None:
        if callable(self._unsub_interval):
            self._unsub_interval()
            self._unsub_interval = None
        if callable(self._unsub_start):
            self._unsub_start()
            self._unsub_start = None

    async def _async_refresh_callback(self, _now: Any = None) -> None:
        await self.async_update()
        self.async_write_ha_state()

    async def async_update(self) -> None:
        """Refresh update metadata from GitHub Releases with ETag caching."""
        if not self._owner_repo or async_get_clientsession is None:
            return
        session = async_get_clientsession(self.hass)
        await async_fetch_github_release(
            session,
            self._owner_repo,
            self._cache,
            installed_version=self._installed,
            channel=self._channel,  # type: ignore[arg-type]
            ttl_seconds=DEFAULT_TTL_SECONDS,
            require_asset=True,
            exact_asset=self._asset_name,
        )
        res = self._cache.last_result
        if res is not None and res.target is not None:
            self._attr_latest_version = res.target.tag_name
            self._attr_release_url = res.target.html_url
            self._attr_release_summary = self._cache.release_summary
        else:
            self._attr_latest_version = self._installed

    async def async_install(
        self,
        version: str | None,
        backup: bool,
        **kwargs: Any,
    ) -> None:
        """Download, verify SHA-256, atomically swap integration, and request restart."""
        del version, backup, kwargs
        res = self._cache.last_result
        if not res or not self._owner_repo or async_get_clientsession is None:
            raise ValueError(f"No installable update available for {self._domain}")

        def _on_progress(event: ProgressEvent) -> None:
            if event.phase in ("downloading", "verifying", "installing"):
                self._attr_in_progress = max(1, min(99, int(event.pct)))
                self.async_write_ha_state()

        self._attr_in_progress = 1
        self.async_write_ha_state()
        try:
            session = async_get_clientsession(self.hass)
            await async_install_integration_release(
                self.hass,
                session,
                owner_repo=self._owner_repo,
                domain=self._domain,
                result=res,
                on_progress=_on_progress,
            )
            self._attr_in_progress = False
            self.async_write_ha_state()
        except Exception:
            self._attr_in_progress = False
            self.async_write_ha_state()
            raise


async def async_setup_self_update(
    hass: Any,
    entry: Any,
    async_add_entities: Any,
    *,
    owner_repo: str | None = None,
    component_dir: Path | None = None,
) -> bool:
    """Add the native self-update entity at most once per integration domain."""
    manifest = load_component_manifest(component_dir)
    domain = str(manifest.get("domain") or getattr(entry, "domain", "integration"))
    flag_key = f"{domain}_self_update_added"
    if hass.data.get(flag_key):
        return False
    hass.data[flag_key] = True
    entity = FaserFIntegrationSelfUpdateEntity(
        hass,
        entry,
        owner_repo=owner_repo,
        component_dir=component_dir,
    )
    async_add_entities([entity])
    return True


__all__ = [
    "DEFAULT_CHECK_INTERVAL",
    "RESTART_REQUIRED_TRANSLATIONS",
    "FaserFIntegrationSelfUpdateEntity",
    "async_setup_self_update",
    "derive_owner_repo_from_manifest",
    "load_component_manifest",
]
