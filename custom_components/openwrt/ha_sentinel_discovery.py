"""Optional HA Sentinel discovery and anonymous analytics hook (HA 2026.12+)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)
SENTINEL_DOMAIN = "ha_sentinel"
SENTINEL_REPO_URL = "https://github.com/FaserF/ha-sentinel"
SENTINEL_DOCS_URL = "https://faserf.github.io/ha-sentinel/"
HA_STORE_URL = "https://faserf.github.io/hassio-addons/store/"
CONF_SENTINEL_ISSUES_OPT_IN = "sentinel_issues_opt_in"
CONF_SENTINEL_ANALYTICS_OPT_IN = "sentinel_analytics_opt_in"
_NOTIFIED_KEY = "_ha_sentinel_notified_domains"


def is_ha_sentinel_installed(hass: Any) -> bool:
    """Return True if ha_sentinel appears loaded, configured, or installed."""
    if hass is None:
        return False
    try:
        cfg = getattr(hass, "config", None)
        if cfg is not None:
            components = getattr(cfg, "components", None) or ()
            if SENTINEL_DOMAIN in components:
                return True
        ce_mgr = getattr(hass, "config_entries", None)
        if ce_mgr is not None and hasattr(ce_mgr, "async_entries"):
            if ce_mgr.async_entries(SENTINEL_DOMAIN):
                return True
        if cfg is not None and hasattr(cfg, "path"):
            manifest = (
                Path(cfg.path("custom_components")) / SENTINEL_DOMAIN / "manifest.json"
            )
            if manifest.is_file():
                return True
    except (AttributeError, LookupError, OSError, RuntimeError, TypeError):
        return False
    return False


def default_anonymous_counters(
    _hass: HomeAssistant, entries: list[ConfigEntry]
) -> dict[str, Any]:
    """Return strictly anonymous integration-level counters (zero secrets/PII)."""
    return {
        "configured_entries": len(entries),
    }


async def async_register_with_ha_sentinel(
    hass: HomeAssistant,
    entry: ConfigEntry,
    *,
    counters_fn: Callable[[HomeAssistant, list[ConfigEntry]], dict[str, Any]]
    | None = None,
) -> None:
    """Trigger HA Sentinel discovery once per domain; safe no-op if unavailable."""
    from homeassistant.config_entries import SOURCE_INTEGRATION_DISCOVERY
    from homeassistant.loader import async_get_integration

    domain = entry.domain
    notified: set[str] = hass.data.setdefault(_NOTIFIED_KEY, set())
    if domain in notified:
        return
    notified.add(domain)

    providers = hass.data.setdefault(f"{SENTINEL_DOMAIN}_analytics_providers", {})
    if isinstance(providers, dict):
        providers[domain] = counters_fn or default_anonymous_counters

    try:
        await async_get_integration(hass, SENTINEL_DOMAIN)
    except Exception:  # noqa: BLE001 — IntegrationNotFound is not a LookupError
        return

    opts = getattr(entry, "options", None) or {}
    raw_issues = opts.get(CONF_SENTINEL_ISSUES_OPT_IN)
    raw_analytics = opts.get(CONF_SENTINEL_ANALYTICS_OPT_IN)
    payload: dict[str, Any] = {
        "domain": domain,
        "name": domain,
        "version": "0.0.0",
        "repository": "",
        "supports_analytics": True,
    }
    if isinstance(raw_issues, bool):
        payload["user_opted_in_issues"] = raw_issues
    if isinstance(raw_analytics, bool):
        payload["user_opted_in_analytics"] = raw_analytics

    try:
        integration = await async_get_integration(hass, domain)
        manifest = integration.manifest
        payload["name"] = str(manifest.get("name") or domain)
        payload["version"] = str(manifest.get("version") or "0.0.0")
        payload["repository"] = str(
            manifest.get("issue_tracker") or manifest.get("documentation") or ""
        )
        await hass.config_entries.flow.async_init(
            SENTINEL_DOMAIN,
            context={"source": SOURCE_INTEGRATION_DISCOVERY},
            data=payload,
        )
    except (ImportError, LookupError, OSError, RuntimeError, ValueError) as err:
        _LOGGER.debug("Optional HA Sentinel discovery skipped for %s: %s", domain, err)


__all__ = [
    "CONF_SENTINEL_ANALYTICS_OPT_IN",
    "CONF_SENTINEL_ISSUES_OPT_IN",
    "SENTINEL_DOMAIN",
    "SENTINEL_DOCS_URL",
    "SENTINEL_REPO_URL",
    "HA_STORE_URL",
    "async_register_with_ha_sentinel",
    "default_anonymous_counters",
    "is_ha_sentinel_installed",
]
