"""Optional HA Sentinel discovery and anonymous analytics hook (HA 2026.12+)."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import SOURCE_INTEGRATION_DISCOVERY, ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

_LOGGER = logging.getLogger(__name__)
_SENTINEL_DOMAIN = "ha_sentinel"
_NOTIFIED_KEY = "_ha_sentinel_notified_domains"


def _collect_anonymous_counters(
    _hass: HomeAssistant, entries: list[ConfigEntry]
) -> dict[str, Any]:
    """Return strictly anonymous integration-level counters (zero secrets/PII)."""
    return {
        "configured_entries": len(entries),
    }


async def async_register_with_ha_sentinel(
    hass: HomeAssistant,
    entry: ConfigEntry,
) -> None:
    """Trigger HA Sentinel discovery once per domain; safe no-op if unavailable."""
    domain = entry.domain
    notified: set[str] = hass.data.setdefault(_NOTIFIED_KEY, set())
    if domain in notified:
        return
    notified.add(domain)

    providers = hass.data.setdefault(f"{_SENTINEL_DOMAIN}_analytics_providers", {})
    if isinstance(providers, dict):
        providers[domain] = _collect_anonymous_counters

    try:
        await async_get_integration(hass, _SENTINEL_DOMAIN)
    except Exception:
        return

    try:
        integration = await async_get_integration(hass, domain)
        manifest = integration.manifest
        repo_url = str(
            manifest.get("issue_tracker") or manifest.get("documentation") or ""
        )
        await hass.config_entries.flow.async_init(
            _SENTINEL_DOMAIN,
            context={"source": SOURCE_INTEGRATION_DISCOVERY},
            data={
                "domain": domain,
                "name": str(manifest.get("name") or domain),
                "version": str(manifest.get("version") or "0.0.0"),
                "repository": repo_url,
                "supports_analytics": True,
            },
        )
    except Exception as err:
        _LOGGER.debug("Optional HA Sentinel discovery skipped for %s: %s", domain, err)
