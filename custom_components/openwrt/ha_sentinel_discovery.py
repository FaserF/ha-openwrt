"""Optional HA Sentinel discovery hook (re-exported from faserf-ha-templates)."""

from __future__ import annotations

from faserf_ha_templates.ha_sentinel_discovery import async_register_with_ha_sentinel
from faserf_ha_templates.ha_sentinel_discovery import (
    default_anonymous_counters as _collect_anonymous_counters,
)

__all__ = ["_collect_anonymous_counters", "async_register_with_ha_sentinel"]
