
# mypy: disable-error-code="attr-defined,has-type"
"""Ubus hostapd fallback and wireless client merge helpers."""

from __future__ import annotations

import logging
from typing import Any

from ..base import ConnectedDevice
from .exceptions import (
    UbusAuthError,
    UbusConnectionError,
    UbusError,
    UbusPermissionError,
    UbusSslError,
    UbusTimeoutError,
)

_LOGGER = logging.getLogger(__name__)


class UbusDevicesHostapdMixin:
    """Mixin for hostapd client discovery and merge helpers."""

    async def _process_hostapd_fallback(
        self,
        devices: dict[str, ConnectedDevice],
        iwinfo_signal_macs: set[str],
        scanned_candidates: set[str] | None = None,
    ) -> None:
        """Fallback: Discover and poll hostapd objects directly."""
        try:
            ubus_objects = await self._list_objects()
            for obj_name in ubus_objects:
                if obj_name.startswith("hostapd."):
                    ifname = obj_name.split(".", 1)[1]
                    try:
                        hostapd_data = await self._call(obj_name, "get_clients")
                        if hostapd_data and isinstance(hostapd_data, dict):
                            clients = hostapd_data.get("clients")
                            if isinstance(clients, dict):
                                self._merge_hostapd_clients(
                                    devices, clients, ifname, iwinfo_signal_macs
                                )
                            if scanned_candidates is not None:
                                scanned_candidates.add(ifname)
                    except (
                        UbusTimeoutError,
                        UbusConnectionError,
                        UbusSslError,
                        UbusPermissionError,
                        UbusAuthError,
                    ):
                        raise
                    except UbusError:
                        if (
                            (
                                scanned_candidates is None
                                or ifname not in scanned_candidates
                            )
                            and self.coordinator
                            and self.coordinator.data
                            and self.coordinator.data.all_connected_devices
                        ):
                            for prev_dev in self.coordinator.data.all_connected_devices:
                                if (
                                    prev_dev.is_wireless
                                    and prev_dev.connected
                                    and prev_dev.interface == ifname
                                    and not self._is_known_wireless(
                                        devices, prev_dev.mac
                                    )
                                ):
                                    dev = devices.setdefault(
                                        prev_dev.mac,
                                        ConnectedDevice(
                                            mac=prev_dev.mac,
                                            ip=prev_dev.ip,
                                            hostname=prev_dev.hostname,
                                            connected=True,
                                            is_wireless=True,
                                            interface=ifname,
                                            connection_type=prev_dev.connection_type,
                                            signal=prev_dev.signal,
                                            noise=prev_dev.noise,
                                            rx_rate=prev_dev.rx_rate,
                                            tx_rate=prev_dev.tx_rate,
                                        ),
                                    )
                                    dev.connected = True
                                    dev.is_wireless = True
                                    dev.interface = ifname
                                    dev.connection_type = (
                                        prev_dev.connection_type or dev.connection_type
                                    )
                                    dev.signal = prev_dev.signal or dev.signal
                                    dev.noise = prev_dev.noise or dev.noise
                                    dev.rx_rate = prev_dev.rx_rate or dev.rx_rate
                                    dev.tx_rate = prev_dev.tx_rate or dev.tx_rate
        except (
            UbusTimeoutError,
            UbusConnectionError,
            UbusSslError,
            UbusPermissionError,
            UbusAuthError,
        ):
            raise
        except Exception as err:
            _LOGGER.debug("_process_hostapd_fallback failed: %s", err or type(err).__name__)

    @staticmethod
    def _is_known_wireless(devices: dict[str, ConnectedDevice], mac: str) -> bool:
        """Return whether this poll already found the client on an interface."""
        dev = devices.get(mac)
        return dev is not None and dev.is_wireless

    def _merge_hostapd_clients(
        self,
        devices: dict[str, ConnectedDevice],
        clients: dict[str, Any],
        ifname: str,
        iwinfo_signal_macs: set[str],
    ) -> None:
        """Merge client data from hostapd into the devices dictionary.

        A signal from iwinfo is kept. Any other one may belong to the interface
        the client just left, so it is replaced together with the interface.
        """
        for mac_addr, client_data in clients.items():
            mac = mac_addr.lower()
            dev = devices.setdefault(mac, ConnectedDevice(mac=mac, connected=True))
            dev.connected = True
            dev.is_wireless = True
            dev.interface = ifname
            self._set_wireless_connection_type(dev, ifname)

            bytes_data = client_data.get("bytes", {})
            if isinstance(bytes_data, dict):
                dev.rx_bytes = bytes_data.get("rx", 0)
                dev.tx_bytes = bytes_data.get("tx", 0)

            if mac not in iwinfo_signal_macs:
                dev.signal = client_data.get("signal", 0)
            if not dev.rx_rate:
                dev.rx_rate = self._get_assoc_rate(client_data, "rx")
            if not dev.tx_rate:
                dev.tx_rate = self._get_assoc_rate(client_data, "tx")

    def _set_wireless_connection_type(self, dev: ConnectedDevice, ifname: str) -> None:
        """Determine specific wireless band from interface name."""
        if not dev.connection_type or dev.connection_type == "wired":
            dev.connection_type = "wireless"
            if "5g" in ifname.lower():
                dev.connection_type = "5GHz"
            elif "2g" in ifname.lower():
                dev.connection_type = "2.4GHz"
