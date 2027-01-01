# mypy: disable-error-code="attr-defined"
from __future__ import annotations

import contextlib
import logging
from typing import Any

from ..base import ConnectedDevice
from .devices_discovery import UbusDevicesDiscoveryMixin
from .devices_neighbors import UbusDevicesNeighborsMixin
from .exceptions import (
    UbusAuthError,
    UbusConnectionError,
    UbusError,
    UbusPermissionError,
    UbusSslError,
    UbusTimeoutError,
)

_LOGGER = logging.getLogger(__name__)
UBUS_JSONRPC_VERSION = "2.0"
UBUS_ID_AUTH = 1
UBUS_ID_CALL = 2


class UbusDevicesMixin(UbusDevicesNeighborsMixin, UbusDevicesDiscoveryMixin):
    """Devices methods for UbusClient."""

    async def get_connected_devices(self) -> list[ConnectedDevice]:
        """Get connected devices by combining DHCP leases, ARP, and wireless clients."""
        devices: dict[str, ConnectedDevice] = {}

        # 1. Start with initial device list from DHCP leases (active and static)
        await self._get_devices_from_dhcp(devices)
        await self._get_devices_from_static_leases(devices)

        # 2. Get active wireless interfaces (preferred source for client scanning)
        wireless_ifaces = []
        if self.packages.wireless is not False:
            try:
                wireless_ifaces = await self.get_wireless_interfaces()
            except Exception as err:
                _LOGGER.debug("get_connected_devices failed: %s", err or type(err).__name__)

        # Also call network.wireless status as fallback/legacy
        wireless_data: dict[str, Any] = {}
        if self.packages.wireless is not False and not wireless_ifaces:
            try:
                wireless_data = await self._call("network.wireless", "status")
            except (
                UbusTimeoutError,
                UbusConnectionError,
                UbusSslError,
                UbusPermissionError,
                UbusAuthError,
            ):
                raise
            except UbusError as err:
                _LOGGER.debug("get_connected_devices failed: %s", err or type(err).__name__)

        # 3. Process wireless associations (iwinfo)
        scanned_wireless_candidates: set[str] = set()
        if wireless_ifaces:
            for wifi_iface in wireless_ifaces:
                candidate_names = [wifi_iface.name]
                if wifi_iface.ifname and wifi_iface.ifname not in candidate_names:
                    candidate_names.append(wifi_iface.ifname)
                if wifi_iface.section and wifi_iface.section not in candidate_names:
                    candidate_names.append(wifi_iface.section)

                found_assoc = False
                for ifname in candidate_names:
                    if not ifname:
                        continue
                    try:
                        assoc = await self._call(
                            "iwinfo", "assoclist", {"device": ifname}
                        )
                        if assoc and isinstance(assoc, dict):
                            results = assoc.get("results", [])
                            for client in results:
                                mac = client.get("mac", "").lower()
                                dev = devices.setdefault(
                                    mac, ConnectedDevice(mac=mac, connected=True)
                                )
                                dev.connected = True
                                dev.is_wireless = True
                                dev.interface = wifi_iface.name or ifname
                                self._set_wireless_connection_type(dev, ifname)
                                dev.signal = client.get("signal", 0)
                                dev.noise = client.get("noise", 0)
                                dev.rx_rate = self._get_assoc_rate(client, "rx")
                                dev.tx_rate = self._get_assoc_rate(client, "tx")
                            found_assoc = True
                            if results:
                                break
                    except (
                        UbusTimeoutError,
                        UbusConnectionError,
                        UbusSslError,
                        UbusPermissionError,
                        UbusAuthError,
                    ):
                        raise
                    except UbusError as err:
                        _LOGGER.debug("get_connected_devices failed: %s", err or type(err).__name__)

                if found_assoc:
                    scanned_wireless_candidates.update(c for c in candidate_names if c)
        elif wireless_data:
            await self._process_iwinfo_assoc(devices, wireless_data)
        else:
            # Fallback: scan all interfaces for iwinfo if network.wireless is missing
            await self._process_iwinfo_fallback(devices)

        # hostapd is merged below and must not replace these signals
        iwinfo_signal_macs = {mac for mac, dev in devices.items() if dev.signal}

        # 4. Process IP neighbor (ARP/NDP) findings
        await self._merge_neighbor_data(devices)

        # 5. Process wireless client details (hostapd)
        if wireless_ifaces:
            for wifi_iface in wireless_ifaces:
                candidate_names = [wifi_iface.name]
                if wifi_iface.ifname and wifi_iface.ifname not in candidate_names:
                    candidate_names.append(wifi_iface.ifname)
                if wifi_iface.section and wifi_iface.section not in candidate_names:
                    candidate_names.append(wifi_iface.section)

                found_hostapd = False
                for ifname in candidate_names:
                    if not ifname:
                        continue
                    try:
                        hostapd_data = await self._call(
                            f"hostapd.{ifname}", "get_clients"
                        )
                        if hostapd_data and isinstance(hostapd_data, dict):
                            clients = hostapd_data.get("clients")
                            if isinstance(clients, dict):
                                self._merge_hostapd_clients(
                                    devices,
                                    clients,
                                    wifi_iface.name or ifname,
                                    iwinfo_signal_macs,
                                )
                                found_hostapd = True
                                if clients:
                                    break
                    except (
                        UbusTimeoutError,
                        UbusConnectionError,
                        UbusSslError,
                        UbusPermissionError,
                        UbusAuthError,
                    ):
                        raise
                    except UbusError as err:
                        _LOGGER.debug("get_connected_devices failed: %s", err or type(err).__name__)

                if found_hostapd:
                    scanned_wireless_candidates.update(c for c in candidate_names if c)

            # Discover and poll any supplemental hostapd objects directly before coordinator fallback
            await self._process_hostapd_fallback(
                devices, iwinfo_signal_macs, scanned_wireless_candidates
            )

            # Wireless coordinator fallback:
            # If neither iwinfo nor hostapd succeeded for an interface (e.g. transient RPC failure),
            # restore cached devices for that interface to avoid flapping.
            if (
                self.coordinator
                and self.coordinator.data
                and self.coordinator.data.all_connected_devices
            ):
                for wifi_iface in wireless_ifaces:
                    candidate_names = [wifi_iface.name]
                    if wifi_iface.ifname and wifi_iface.ifname not in candidate_names:
                        candidate_names.append(wifi_iface.ifname)
                    if wifi_iface.section and wifi_iface.section not in candidate_names:
                        candidate_names.append(wifi_iface.section)

                    stable_id = None
                    if self.coordinator and hasattr(
                        self.coordinator, "interface_to_stable_id"
                    ):
                        stable_id = (
                            self.coordinator.interface_to_stable_id.get(wifi_iface.name)
                            or (
                                wifi_iface.section
                                and self.coordinator.interface_to_stable_id.get(
                                    wifi_iface.section
                                )
                            )
                            or (
                                wifi_iface.ifname
                                and self.coordinator.interface_to_stable_id.get(
                                    wifi_iface.ifname
                                )
                            )
                        )

                    def _is_cand_scanned(
                        c: str,
                        s_id: str | None = stable_id,
                        r_name: str | None = wifi_iface.radio,
                    ) -> bool:
                        if c in scanned_wireless_candidates:
                            return True
                        if (
                            s_id
                            and self.coordinator
                            and hasattr(self.coordinator, "interface_to_stable_id")
                        ):
                            if any(
                                self.coordinator.interface_to_stable_id.get(s) == s_id
                                for s in scanned_wireless_candidates
                            ):
                                return True
                        for s in scanned_wireless_candidates:
                            if r_name and (
                                s.startswith(r_name)
                                or r_name.replace("radio", "phy") in s
                            ):
                                return True
                        return False

                    if any(_is_cand_scanned(c) for c in candidate_names if c):
                        continue

                    for prev_dev in self.coordinator.data.all_connected_devices:
                        if (
                            prev_dev.is_wireless
                            and prev_dev.connected
                            and prev_dev.interface in candidate_names
                            and not _is_cand_scanned(prev_dev.interface)
                            and not self._is_known_wireless(devices, prev_dev.mac)
                        ):
                            dev = devices.setdefault(
                                prev_dev.mac,
                                ConnectedDevice(
                                    mac=prev_dev.mac,
                                    ip=prev_dev.ip,
                                    hostname=prev_dev.hostname,
                                    connected=True,
                                    is_wireless=True,
                                    interface=wifi_iface.name or prev_dev.interface,
                                    connection_type=prev_dev.connection_type,
                                    signal=prev_dev.signal,
                                    noise=prev_dev.noise,
                                    rx_rate=prev_dev.rx_rate,
                                    tx_rate=prev_dev.tx_rate,
                                ),
                            )
                            dev.connected = True
                            dev.is_wireless = True
                            dev.interface = wifi_iface.name or prev_dev.interface
                            dev.connection_type = (
                                prev_dev.connection_type or dev.connection_type
                            )
                            dev.signal = prev_dev.signal or dev.signal
                            dev.noise = prev_dev.noise or dev.noise
                            dev.rx_rate = prev_dev.rx_rate or dev.rx_rate
                            dev.tx_rate = prev_dev.tx_rate or dev.tx_rate
        elif wireless_data and self.packages.wireless is not False:
            await self._process_hostapd_clients(
                devices, wireless_data, iwinfo_signal_macs
            )

        # 6. Supplemental source: Bridge FDB (Forwarding Database)
        # This helps identifying which physical port a wired device is on
        if self.trust_bridge_fdb:
            await self._process_bridge_fdb(devices)

        # Final cleanup/standardization
        for dev in devices.values():
            if not dev.connection_type:
                dev.connection_type = "wireless" if dev.is_wireless else "wired"

        return list(devices.values())

    async def _get_devices_from_dhcp(self, devices: dict[str, ConnectedDevice]) -> None:
        """Populate initial device list from DHCP leases."""
        try:
            leases = await self.get_dhcp_leases()
            for lease in leases:
                mac = lease.mac.lower()
                devices[mac] = ConnectedDevice(
                    mac=mac,
                    ip=lease.ip,
                    hostname=lease.hostname,
                    is_wireless=False,
                    connected=False,
                )
        except (
            UbusTimeoutError,
            UbusConnectionError,
            UbusSslError,
            UbusPermissionError,
            UbusAuthError,
        ):
            raise
        except Exception as err:
            _LOGGER.debug("_get_devices_from_dhcp failed: %s", err or type(err).__name__)

    async def get_local_macs(self) -> set[str]:
        """Get all MAC addresses belonging to the router's physical and virtual interfaces."""
        macs = set()
        with contextlib.suppress(Exception):
            status = await self._call("network.device", "status")
            if status and isinstance(status, dict):
                for dev_info in status.values():
                    if isinstance(dev_info, dict) and (mac := dev_info.get("macaddr")):
                        macs.add(mac.lower())
        return macs

    async def get_local_ips(self) -> set[str]:
        """Get all IP addresses belonging to the router."""
        ips = set()
        with contextlib.suppress(Exception):
            dump = await self._call("network.interface", "dump")
            if dump and isinstance(dump, dict) and (ifaces := dump.get("interface")):
                for iface in ifaces:
                    if not isinstance(iface, dict):
                        continue
                    # IPv4
                    for addr in iface.get("ipv4-address", []):
                        if isinstance(addr, dict) and (address := addr.get("address")):
                            ips.add(address)
                    # IPv6
                    for addr in iface.get("ipv6-address", []):
                        if isinstance(addr, dict) and (address := addr.get("address")):
                            ips.add(address)
        return ips
