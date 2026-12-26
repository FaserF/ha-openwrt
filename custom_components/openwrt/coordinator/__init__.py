"""Data update coordinator for OpenWrt integration.

Manages periodic data fetching from the OpenWrt device and firmware
update checking against the official OpenWrt release API.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers import (
    device_registry as dr,
)
from homeassistant.helpers import (
    entity_registry as er,
)
from homeassistant.helpers import (
    storage,
)
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)

try:
    from homeassistant.helpers.update_coordinator import UpdateFailedUnreachable
except ImportError:
    UpdateFailedUnreachable = UpdateFailed  # type: ignore[misc,assignment]

from ..api.base import OpenWrtClient, OpenWrtData
from ..const import (
    CONF_CHECK_FIRMWARE_UPDATES,
    CONF_CONNECTION_TYPE,
    CONF_CONSIDER_HOME,
    CONF_ENABLE_NLBWMON_SENSORS,
    CONF_ENABLE_SNORT_SENSORS,
    CONF_GPS_MODEM_ENABLED,
    CONF_GPS_MODEM_PORT,
    CONF_GPS_POLL_INTERVAL,
    CONF_MANUAL_TRACKED_DEVICES,
    CONF_MQTT_PRESENCE,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_REVERSE_DNS,
    CONF_SKIP_RANDOM_MAC,
    CONF_SSH_KEY,
    CONF_TRACK_DEVICES,
    CONF_TRACKED_DEVICES,
    CONF_UBUS_PATH,
    CONF_UPDATE_INTERVAL,
    CONF_USE_SSL,
    CONF_USERNAME,
    CONF_VERIFY_SSL,
    DATA_COORDINATOR,
    DEFAULT_CHECK_FIRMWARE_UPDATES,
    DEFAULT_CONSIDER_HOME,
    DEFAULT_GPS_MODEM_PORT,
    DEFAULT_GPS_POLL_INTERVAL,
    DEFAULT_REVERSE_DNS,
    DEFAULT_SKIP_RANDOM_MAC,
    DEFAULT_TRACK_DEVICES,
    DEFAULT_UPDATE_INTERVAL,
    DOMAIN,
)
from ..helpers import format_ap_device_id, get_via_device
from ..repairs import (
    async_delete_connection_lost_repair,
)
from .client import create_client
from .device_registry import DeviceRegistryMixin
from .discovery import DiscoveryMixin
from .features import FeaturesMixin
from .fetch import FetchMixin
from .firmware import (
    FIRMWARE_CHECK_INTERVAL,
    FIRMWARE_FIRST_CHECK_DELAY,
    SNAPSHOT_TARGET_MAP,
    FirmwareMixin,
)
from .network import NetworkMixin
from .tracking import TrackingMixin, _clean_hostname_entry

__all__ = [
    "CONF_CONNECTION_TYPE",
    "CONF_CONSIDER_HOME",
    "CONF_ENABLE_NLBWMON_SENSORS",
    "CONF_ENABLE_SNORT_SENSORS",
    "CONF_GPS_MODEM_ENABLED",
    "CONF_GPS_MODEM_PORT",
    "CONF_GPS_POLL_INTERVAL",
    "CONF_MANUAL_TRACKED_DEVICES",
    "CONF_MQTT_PRESENCE",
    "CONF_PASSWORD",
    "CONF_PORT",
    "CONF_REVERSE_DNS",
    "CONF_SKIP_RANDOM_MAC",
    "CONF_SSH_KEY",
    "CONF_TRACK_DEVICES",
    "CONF_TRACKED_DEVICES",
    "CONF_UBUS_PATH",
    "CONF_UPDATE_INTERVAL",
    "CONF_USE_SSL",
    "CONF_USERNAME",
    "CONF_VERIFY_SSL",
    "DATA_COORDINATOR",
    "DEFAULT_CONSIDER_HOME",
    "DEFAULT_GPS_MODEM_PORT",
    "DEFAULT_GPS_POLL_INTERVAL",
    "DEFAULT_REVERSE_DNS",
    "DEFAULT_SKIP_RANDOM_MAC",
    "DEFAULT_TRACK_DEVICES",
    "DEFAULT_UPDATE_INTERVAL",
    "DOMAIN",
    "DeviceRegistryMixin",
    "DiscoveryMixin",
    "FIRMWARE_CHECK_INTERVAL",
    "FIRMWARE_FIRST_CHECK_DELAY",
    "FeaturesMixin",
    "FirmwareMixin",
    "NetworkMixin",
    "OpenWrtDataCoordinator",
    "SNAPSHOT_TARGET_MAP",
    "TrackingMixin",
    "_clean_hostname_entry",
    "create_client",
    "dr",
    "er",
    "format_ap_device_id",
    "get_via_device",
]

_LOGGER = logging.getLogger(__name__)

# While the router reboots, poll it on this fixed interval (no backoff),
# abandon a poll that takes longer than REBOOT_POLL_TIMEOUT (a healthy one
# takes a few seconds), and give up waiting for it after REBOOT_TIMEOUT.
REBOOT_POLL_INTERVAL = timedelta(seconds=10)
REBOOT_POLL_TIMEOUT = timedelta(seconds=30)
REBOOT_TIMEOUT = timedelta(minutes=10)


class OpenWrtDataCoordinator(
    FetchMixin,
    FeaturesMixin,
    NetworkMixin,
    TrackingMixin,
    DiscoveryMixin,
    DeviceRegistryMixin,
    FirmwareMixin,
    DataUpdateCoordinator[OpenWrtData],
):
    """Coordinator for fetching data from an OpenWrt device."""

    config_entry: ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: ConfigEntry,
        client: OpenWrtClient,
    ) -> None:
        """Initialize."""
        self.client = client
        self.client.coordinator = self
        self.hass = hass
        self.config_entry = config_entry
        self.in_reboot_installation = False
        self._reboot_started = 0.0
        self._reboot_since = 0.0
        self._fetch_timeout: asyncio.Timeout | None = None
        self._firmware_checked = False
        self._firmware_revision: str | None = None
        self._device_info_refresh_pending = False
        # Run the first firmware check FIRMWARE_FIRST_CHECK_DELAY after setup:
        # late enough to keep external GitHub/ASU calls off the startup path,
        # soon enough that a restart or reload does not hide updates for a
        # whole FIRMWARE_CHECK_INTERVAL. Then check every interval as usual.
        now = self.hass.loop.time() if self.hass and self.hass.loop else 0.0
        self._last_firmware_check: float = (
            now
            - FIRMWARE_CHECK_INTERVAL.total_seconds()
            + FIRMWARE_FIRST_CHECK_DELAY.total_seconds()
        )
        self._last_gps_check: float = -86400.0  # Force check on startup
        self._last_update_time: float = 0.0
        self._device_history: dict[str, dict[str, Any]] = {}
        self._wireless_last_seen: dict[str, float] = {}
        self._device_last_seen: dict[str, float] = {}
        self.last_successful_update: datetime | None = None
        self._prev_network_stats: dict[str, dict[str, int]] = {}
        self._mqtt_discovered: set[str] = set()
        self._mqtt_discovery_started = False
        self._mqtt_cleanup_done = False
        self._mqtt_presence_configured = False
        # Interface name to stable identifier mapping (for AP devices)
        self.interface_to_stable_id: dict[str, str] = {}
        self.active_device_identifiers: set[tuple[str, str]] = set()
        unique_id = self.config_entry.unique_id
        if unique_id and len(unique_id.replace(":", "")) == 12:
            try:
                self.router_id = dr.format_mac(unique_id)
            except Exception:
                self.router_id = unique_id
        else:
            self.router_id = unique_id or self.config_entry.data[CONF_HOST]

        self._last_version: str | None = None
        self._boot_time: datetime | None = None
        self._last_uptime: int | None = None
        # MWAN3 availability since the router last booted, kept on the
        # router's own monotonic uptime rather than on a wall clock.
        self._mwan_first_online: dict[str, float] = {}
        self._mwan_offline_total: dict[str, float] = {}
        self._mwan_offline_since: dict[str, float] = {}
        self._mwan_last_uptime: dict[str, float] = {}
        self._mwan_online_start: dict[str, float] = {}
        self._mwan_sample: dict[str, tuple[float, float, float]] = {}
        self._mwan_boot_epoch: float | None = None
        self._mwan_totals_loaded = False
        self._mwan_store: storage.Store = storage.Store(
            hass,
            1,
            f"{DOMAIN}_{config_entry.entry_id}_mwan_totals",
        )
        self._store: storage.Store = storage.Store(
            hass,
            1,
            f"{DOMAIN}_{config_entry.entry_id}_history",
        )
        # Shared hostname store across entries so APs can access resolved names without DHCP
        self._hostname_store: storage.Store = hass.data.setdefault(
            DOMAIN, {}
        ).setdefault("hostname_store", storage.Store(hass, 1, f"{DOMAIN}_hostnames"))

        update_interval = self.config_entry.options.get(
            CONF_UPDATE_INTERVAL,
            self.config_entry.data.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL),
        )
        self._configured_update_interval = update_interval
        self._current_backoff_interval = update_interval

        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=config_entry.data.get(CONF_HOST, "unknown"),
            update_interval=timedelta(seconds=update_interval),
        )

    async def async_reboot(self) -> None:
        """Reboot the router and show it as rebooting until it is back."""
        if not await self.client.reboot():
            msg = "the router did not accept the reboot command"
            raise HomeAssistantError(msg)
        self.async_set_rebooting()

    @callback
    def async_set_rebooting(self, since: float | None = None) -> None:
        """Mark the router as rebooting and poll it quickly until it is back.

        Entities go unavailable right away. The state ends at the first poll
        that finds the router booted after `since` (a loop time, default now),
        or REBOOT_TIMEOUT after this call.
        """
        _LOGGER.info(
            "%s is rebooting, polling every %s s until it is back",
            self.client.host,
            REBOOT_POLL_INTERVAL.total_seconds(),
        )
        self.in_reboot_installation = True
        self._reboot_started = self.hass.loop.time()
        self._reboot_since = self._reboot_started if since is None else since
        # A poll that failed just before this, as the router went down, may
        # have raised it
        async_delete_connection_lost_repair(self.hass, self.config_entry)
        # Polled like a backoff step, so the next success restores the interval
        self._current_backoff_interval = int(REBOOT_POLL_INTERVAL.total_seconds())
        self.update_interval = REBOOT_POLL_INTERVAL
        self.last_update_success = False
        self.async_update_listeners()
        self._schedule_refresh()
        # Refreshes run one at a time, so bound a poll already in flight too:
        # it was started without a timeout and may hang while the router goes
        # down, holding up the next poll. An expired timeout cannot be moved.
        if self._fetch_timeout is not None and not self._fetch_timeout.expired():
            self._fetch_timeout.reschedule(
                asyncio.get_running_loop().time() + REBOOT_POLL_TIMEOUT.total_seconds()
            )

    async def _async_update_data(self) -> OpenWrtData:
        """Fetch data."""
        # _reboot_started is set by async_set_rebooting(): on a reboot, or once
        # a firmware install has started sysupgrade.
        if (
            self._reboot_started
            and self.hass.loop.time() - self._reboot_started
            > REBOOT_TIMEOUT.total_seconds()
        ):
            _LOGGER.warning(
                "%s did not come back within %s after the reboot",
                self.client.host,
                REBOOT_TIMEOUT,
            )
            self.in_reboot_installation = False
            self._reboot_started = 0.0
        try:
            # No time limit outside the reboot state
            try:
                async with asyncio.timeout(
                    REBOOT_POLL_TIMEOUT.total_seconds()
                    if self._reboot_started
                    else None
                ) as self._fetch_timeout:
                    data = await self._async_fetch_all_data()
            finally:
                self._fetch_timeout = None
            await self._async_resolve_reverse_dns(data)
            # An uptime longer than the time since the reboot (or firmware
            # install) was sent means the router has not gone down yet.
            # Checked after the last await before the reboot state ends, as the
            # reboot may have been sent while this poll was in flight. An
            # uptime of 0 means it could not be read; it ends the state only
            # for a router that never reports one.
            uptime = data.system_resources.uptime
            if self._reboot_started and (
                uptime >= self.hass.loop.time() - self._reboot_since
                or (not uptime and self._last_uptime)
            ):
                raise UpdateFailed("Router has not rebooted yet")
            self.last_successful_update = datetime.now()
            if self.in_reboot_installation:
                _LOGGER.info("Device rebooted successfully, connection restored.")
                self.in_reboot_installation = False
                self._reboot_started = 0.0
                self._device_info_refresh_pending = True
            # Reset backoff on success
            if self._current_backoff_interval != self._configured_update_interval:
                self._current_backoff_interval = self._configured_update_interval
                self.update_interval = timedelta(
                    seconds=self._configured_update_interval
                )
                _LOGGER.info(
                    "Connection re-established, resetting update interval to default (%s s)",
                    self._configured_update_interval,
                )
        except ConfigEntryAuthFailed:
            # Home Assistant starts the reauthentication flow
            raise
        except Exception as err:
            err_detail = str(err) or type(err).__name__
            exc_cls = (
                UpdateFailedUnreachable
                if isinstance(err, UpdateFailedUnreachable)
                else UpdateFailed
            )
            if self._reboot_started:
                _LOGGER.debug(
                    "%s is rebooting (%s). Polling again in %s seconds.",
                    self.client.host,
                    err_detail,
                    REBOOT_POLL_INTERVAL.total_seconds(),
                )
                raise exc_cls(f"Error fetching data: {err_detail}") from err
            # Double backoff up to 10 minutes (600 seconds)
            self._current_backoff_interval = min(
                self._current_backoff_interval * 2, 600
            )
            self.update_interval = timedelta(seconds=self._current_backoff_interval)
            _LOGGER.warning(
                "Update failed: %s. Backing off next poll to %s seconds",
                err_detail,
                self._current_backoff_interval,
            )
            raise exc_cls(f"Error fetching data: {err_detail}") from err

        async_delete_connection_lost_repair(self.hass, self.config_entry)

        await self._async_refresh_device_info_after_reboot(data)
        self._async_sync_firmware_state(data)

        # Periodic firmware checks (wrapped in try-except to prevent crashing the whole coordinator)
        now = self.hass.loop.time()
        check_enabled = self.config_entry.options.get(
            CONF_CHECK_FIRMWARE_UPDATES, DEFAULT_CHECK_FIRMWARE_UPDATES
        )
        if check_enabled and self._firmware_check_due(now):
            self._last_firmware_check = now
            try:
                await self._check_firmware_update(data)
            except Exception as err:
                _LOGGER.debug("Firmware update check failed: %s", err)
            else:
                distro = (data.device_info.release_distribution or "").strip().lower()
                if data.firmware_latest_version or distro not in ("openwrt", ""):
                    self._firmware_checked = True

        # Calculate stabilized boot time
        uptime = data.system_resources.uptime
        if uptime > 0:
            await self._async_update_boot_time(data, uptime)

        self._async_process_network_rates(data, now)
        self._last_update_time = now

        await self._async_update_device_registry(data)

        await self._async_filter_and_track_devices(data)

        await self._async_save_history()

        self._async_check_stale_permissions(data)

        # Update global wireless state for device trackers
        self._async_update_global_wireless_state(data)

        await self._async_poll_subfeatures_and_gps(data)

        # A reboot sent while this poll was past the uptime check: it read the
        # router before it went down, so do not show it as available again.
        if self._reboot_started:
            raise UpdateFailed("Router has not rebooted yet")
        return data

    async def async_shutdown(self) -> None:
        """Shut down the coordinator and disconnect."""
        await super().async_shutdown()
        await self.client.disconnect()


# Re-exported symbols expected by tests patching custom_components.openwrt.coordinator.*
from homeassistant.util import dt as dt_util  # noqa: E402, F401

from ..repairs import async_create_connection_lost_repair  # noqa: E402, F401
