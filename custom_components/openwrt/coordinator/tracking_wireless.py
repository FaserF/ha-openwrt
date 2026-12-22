# mypy: disable-error-code="attr-defined"
"""Global wireless state synchronization mixin for OpenWrt coordinator."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from homeassistant.const import CONF_HOST
from homeassistant.core import callback

from ..api.base import OpenWrtData
from ..const import CONF_CONSIDER_HOME, DEFAULT_CONSIDER_HOME, DOMAIN
from ..helpers import normalize_band

_LOGGER = logging.getLogger(__name__)


class TrackingWirelessMixin:
    """Mixin for synchronizing global wireless client state across trackers."""

    @callback
    def _async_update_global_wireless_state(self, data: OpenWrtData) -> None:
        """Update global wireless state for device trackers."""
        domain_data = self.hass.data.setdefault(DOMAIN, {})
        wireless_states = domain_data.setdefault("tracker_wireless_state", {})
        all_trackers = domain_data.get("all_trackers", {})

        affected_macs: set[str] = set()

        for device in data.connected_devices:
            if not device.mac:
                continue
            mac = device.mac.lower()

            # Authority: Only wireless connected devices update the state
            if device.is_wireless and device.connected:
                ap_name = self.config_entry.title or self.config_entry.data.get(
                    CONF_HOST
                )
                band = ""
                ssid = ""
                if device.interface:
                    for wifi in data.wireless_interfaces:
                        if device.interface in {wifi.name, wifi.section, wifi.ifname}:
                            band = (
                                normalize_band(wifi.band or wifi.frequency)
                                if wifi.band or wifi.frequency
                                else ""
                            )
                            ssid = wifi.ssid or ""
                            break
                wireless_states[mac] = {
                    "owner_entry_id": self.config_entry.entry_id,
                    "last_seen": datetime.now(),
                    "connected": True,
                    "connected_ap": ap_name,
                    "connected_ap_entry_id": self.config_entry.entry_id,
                    "interface": device.interface,
                    "signal_strength": device.signal,
                    "connection_type": device.connection_type,
                    "band": band,
                    "ssid": ssid,
                }
                affected_macs.add(mac)
            elif (
                wireless_states.get(mac, {}).get("owner_entry_id")
                == self.config_entry.entry_id
            ):
                # If we were the owner but no longer see it wireless/connected, mark as away
                # only after consider_home window has passed to prevent false positives during reboots
                consider_home_sec = self.config_entry.options.get(
                    CONF_CONSIDER_HOME,
                    self.config_entry.data.get(
                        CONF_CONSIDER_HOME, DEFAULT_CONSIDER_HOME
                    ),
                )
                state = wireless_states[mac]
                last_seen_dt = state.get("last_seen", datetime.min)
                if (datetime.now() - last_seen_dt).total_seconds() >= consider_home_sec:
                    if state.get("connected"):
                        state["connected"] = False
                        affected_macs.add(mac)

        # 4. Global cleanup for stale entries (safety timeout)
        # If an AP goes offline or is removed, its owned devices might stay 'home' forever.
        # We clear any entry that hasn't been updated by ANYONE for more than 10 minutes.
        stale_threshold = datetime.now() - timedelta(minutes=10)
        for mac, state in list(wireless_states.items()):
            if state.get("last_seen", datetime.min) < stale_threshold:
                if state.get("connected"):
                    _LOGGER.debug(
                        "Clearing stale global wireless state for %s (no update for 10m)",
                        mac,
                    )
                    state["connected"] = False
                    affected_macs.add(mac)

        # Notify all trackers for the affected MACs
        for mac in affected_macs:
            trackers = all_trackers.get(mac, [])
            for tracker in trackers:
                if tracker.hass:
                    tracker.async_write_ha_state()
