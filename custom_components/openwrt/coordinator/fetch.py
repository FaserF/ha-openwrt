# mypy: disable-error-code="attr-defined,has-type"
"""Data fetch, setup, history persistence, boot time, and GPS helpers."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

import aiohttp
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import UpdateFailed

try:
    from homeassistant.helpers.update_coordinator import UpdateFailedUnreachable
except ImportError:
    UpdateFailedUnreachable = UpdateFailed  # type: ignore[misc,assignment]
from homeassistant.util import dt as dt_util

from ..api import AUTH_ERRORS
from ..api.base import OpenWrtData
from ..api.luci_rpc import LuciRpcError, LuciRpcPackageMissingError
from ..api.ssh import SshError
from ..api.ubus import (
    UbusConnectionError,
    UbusError,
    UbusPackageMissingError,
    UbusTimeoutError,
)
from ..const import (
    CONF_ENABLE_NLBWMON_SENSORS,
    CONF_ENABLE_SNORT_SENSORS,
    CONF_GPS_MODEM_ENABLED,
    CONF_GPS_MODEM_PORT,
    CONF_GPS_POLL_INTERVAL,
    CONF_MQTT_PRESENCE,
    DEFAULT_GPS_MODEM_PORT,
    DEFAULT_GPS_POLL_INTERVAL,
    DOMAIN,
)
from ..repairs import (
    async_create_connection_lost_repair,
    async_create_missing_packages_repair,
)

_LOGGER = logging.getLogger(__name__)


class FetchMixin:
    """Mixin for coordinator setup, history, fetching, boot time, and GPS polling."""

    async def _async_setup(self) -> None:
        """Set up (connect to device)."""
        try:
            stored_data = await self._store.async_load()
            if stored_data:
                loaded_devices: dict[str, Any] = {}
                if isinstance(stored_data, dict) and "devices" in stored_data:
                    loaded_devices = stored_data.get("devices", {})
                    self._last_version = stored_data.get("last_version")
                    self._mqtt_cleanup_done = stored_data.get(
                        "mqtt_cleanup_done", False
                    )
                    self._mqtt_presence_configured = stored_data.get(
                        "mqtt_presence_configured", False
                    )
                elif isinstance(stored_data, dict):
                    loaded_devices = stored_data

                if isinstance(loaded_devices, dict):
                    for mac, hist in loaded_devices.items():
                        if isinstance(hist, dict):
                            self._device_history[mac] = hist

                _LOGGER.debug(
                    "Loaded %s devices from persistent history (last_version: %s)",
                    len(self._device_history),
                    self._last_version,
                )

                domain_data = self.hass.data.setdefault(DOMAIN, {})
                wireless_history = domain_data.setdefault("wireless_history", {})
                for mac, hist in self._device_history.items():
                    if hist.get("is_wireless"):
                        wireless_history[mac.lower()] = True
        except Exception as err:
            _LOGGER.warning("Could not load persistent history: %s", err)

        for attempt in range(1, 4):
            try:
                _LOGGER.debug(
                    "Connecting to OpenWrt device (attempt %s/3)",
                    attempt,
                )
                if not self.client.connected:
                    await self.client.connect()

                self.last_update_success = True
                _LOGGER.info("Successfully connected to OpenWrt device")
                break
            except Exception as err:
                if attempt < 3:
                    _LOGGER.debug(
                        "Initial connection attempt %s/3 failed, retrying in 5s: %s",
                        attempt,
                        err,
                    )
                    await asyncio.sleep(5)
                else:
                    _LOGGER.warning(
                        "Initial connection failed after 3 attempts: %s. "
                        "Integration will retry in the background.",
                        err,
                    )
                    self.last_update_success = False

    async def _async_update_boot_time(self, data: OpenWrtData, uptime: int) -> None:
        """Calculate stabilized boot time and update MWAN boot totals."""
        utc_now = dt_util.utcnow()
        boot_time_raw = utc_now - timedelta(seconds=uptime)
        new_boot_time = (boot_time_raw + timedelta(seconds=30)).replace(
            second=0, microsecond=0
        )

        rebooted = self._last_uptime is not None and uptime < (self._last_uptime - 10)

        if self._boot_time is None or rebooted:
            if rebooted:
                _LOGGER.info(
                    "Reboot detected on %s (uptime decreased from %s to %s)",
                    self.client.host,
                    self._last_uptime,
                    uptime,
                )
            self._boot_time = new_boot_time
        else:
            diff = abs((new_boot_time - self._boot_time).total_seconds())
            if diff > 60:
                _LOGGER.debug(
                    "Boot time drifted significantly (>60s), updating: %s",
                    self._boot_time,
                )
                self._boot_time = new_boot_time

        data.boot_time = self._boot_time
        self._last_uptime = uptime

        await self._async_update_mwan_boot_totals(data, uptime, rebooted)

    async def _async_save_history(self) -> None:
        """Persist device history and MQTT flags."""
        try:
            await self._store.async_save(
                {
                    "devices": self._device_history,
                    "last_version": self._last_version,
                    "mqtt_cleanup_done": self._mqtt_cleanup_done,
                    "mqtt_presence_configured": self._mqtt_presence_configured,
                }
            )
        except Exception as err:
            _LOGGER.warning("Could not save persistent history: %s", err)

    async def _async_poll_subfeatures_and_gps(self, data: OpenWrtData) -> None:
        """Fetch optional sub-features and GPS location concurrently."""
        sub_tasks = []
        if self.config_entry.options.get(CONF_MQTT_PRESENCE, False):
            sub_tasks.append(self._async_fetch_mqtt_presence_data(data))

        if self.config_entry.options.get(
            CONF_ENABLE_NLBWMON_SENSORS,
            self.config_entry.data.get(CONF_ENABLE_NLBWMON_SENSORS, False),
        ):
            sub_tasks.append(self._async_fetch_nlbwmon_top_hosts_data(data))

        if self.config_entry.options.get(
            CONF_ENABLE_SNORT_SENSORS,
            self.config_entry.data.get(CONF_ENABLE_SNORT_SENSORS, False),
        ):
            sub_tasks.append(self._async_fetch_snort_data(data))

        if sub_tasks:
            await asyncio.gather(*sub_tasks, return_exceptions=True)

        if self.config_entry.options.get(CONF_GPS_MODEM_ENABLED, False):
            await self._async_update_gps(data)

    async def _async_update_gps(self, data: OpenWrtData) -> None:
        """Poll QModem GPS coordinates and carry forward previous values."""
        data.qmodem_info.enabled = True
        gps_port = self.config_entry.options.get(
            CONF_GPS_MODEM_PORT, DEFAULT_GPS_MODEM_PORT
        )
        gps_interval = self.config_entry.options.get(
            CONF_GPS_POLL_INTERVAL, DEFAULT_GPS_POLL_INTERVAL
        )
        now_time = self.hass.loop.time()
        if now_time - self._last_gps_check >= gps_interval:
            self._last_gps_check = now_time
            from ..helpers.gps import async_update_gps_location

            data.qmodem_info.gps_last_update_attempted = dt_util.now()

            try:
                res = await async_update_gps_location(self.hass, self.client, gps_port)
                if res:
                    lat, lon, last_update = res
                    data.qmodem_info.gps_latitude = lat
                    data.qmodem_info.gps_longitude = lon
                    data.qmodem_info.gps_last_update = last_update
                    data.qmodem_info.gps_last_update_successful = last_update
                    data.qmodem_info.gps_last_update_ok = True
                else:
                    data.qmodem_info.gps_last_update_ok = False
            except Exception as gps_err:
                _LOGGER.debug("GPS location update failed: %s", gps_err)
                data.qmodem_info.gps_last_update_ok = False

        if self.data and self.data.qmodem_info:
            if data.qmodem_info.gps_latitude is None:
                data.qmodem_info.gps_latitude = self.data.qmodem_info.gps_latitude
            if data.qmodem_info.gps_longitude is None:
                data.qmodem_info.gps_longitude = self.data.qmodem_info.gps_longitude
            if data.qmodem_info.gps_last_update is None:
                val = self.data.qmodem_info.gps_last_update
                if isinstance(val, str):
                    val = dt_util.parse_datetime(val)
                data.qmodem_info.gps_last_update = val
            if data.qmodem_info.gps_last_update_successful is None:
                val = self.data.qmodem_info.gps_last_update_successful
                if isinstance(val, str):
                    val = dt_util.parse_datetime(val)
                data.qmodem_info.gps_last_update_successful = val
            if data.qmodem_info.gps_last_update_attempted is None:
                val = self.data.qmodem_info.gps_last_update_attempted
                if isinstance(val, str):
                    val = dt_util.parse_datetime(val)
                data.qmodem_info.gps_last_update_attempted = val
            if data.qmodem_info.gps_last_update_ok is None:
                data.qmodem_info.gps_last_update_ok = (
                    self.data.qmodem_info.gps_last_update_ok
                )

    async def _async_fetch_all_data(self) -> OpenWrtData:
        """Fetch all data with retry logic."""
        if not self.client.connected:
            try:
                await self.client.connect()
            except AUTH_ERRORS as err:
                self.client._connected = False
                raise ConfigEntryAuthFailed(f"Authentication failed: {err}") from err
            except Exception as err:
                self.client._connected = False
                err_detail = str(err) or type(err).__name__
                raise UpdateFailedUnreachable(f"Cannot connect: {err_detail}") from err

        try:
            _LOGGER.debug("Fetching all data from OpenWrt device")
            data = await self.client.get_all_data()

            if not data.network_interfaces and (
                self.data is None or self.data.network_interfaces
            ):
                _LOGGER.debug(
                    "Fetched data is missing core network interfaces, retrying in 2s..."
                )
                await asyncio.sleep(2)
                data = await self.client.get_all_data()

            return data
        except AUTH_ERRORS as err:
            self.client._connected = False
            raise ConfigEntryAuthFailed(f"Authentication failed: {err}") from err
        except (UbusPackageMissingError, LuciRpcPackageMissingError) as err:
            self.client._connected = False
            packages = (
                ["uhttpd-mod-ubus"] if "ubus" in str(err).lower() else ["luci-mod-rpc"]
            )
            async_create_missing_packages_repair(self.hass, self.config_entry, packages)
            raise UpdateFailed(f"Missing required OpenWrt package: {err}") from err
        except (
            TimeoutError,
            UbusTimeoutError,
            UbusConnectionError,
            UbusError,
            LuciRpcError,
            SshError,
            aiohttp.ClientError,
        ) as err:
            _LOGGER.debug("Data fetch failed, attempting reconnect and retry: %s", err)
            try:
                await self.client.connect()
                return await self.client.get_all_data()
            except AUTH_ERRORS as retry_err:
                self.client._connected = False
                raise ConfigEntryAuthFailed(
                    f"Authentication failed: {retry_err}"
                ) from retry_err
            except Exception as retry_err:
                self.client._connected = False
                if not self._reboot_started:
                    _LOGGER.warning(
                        "Updating data failed: %s",
                        retry_err or type(retry_err).__name__,
                    )
                    async_create_connection_lost_repair(self.hass, self.config_entry)
                err_detail = str(retry_err) or type(retry_err).__name__
                exc_cls = (
                    UpdateFailedUnreachable
                    if isinstance(
                        retry_err,
                        (
                            TimeoutError,
                            OSError,
                            UbusTimeoutError,
                            UbusConnectionError,
                            SshError,
                            aiohttp.ClientError,
                        ),
                    )
                    else UpdateFailed
                )
                raise exc_cls(f"Error fetching data: {err_detail}") from retry_err
        except Exception as err:
            _LOGGER.exception("Unexpected error updating OpenWrt data: %s", err)
            self.client._connected = False
            err_detail = str(err) or type(err).__name__
            raise UpdateFailed(f"Unexpected error: {err_detail}") from err
