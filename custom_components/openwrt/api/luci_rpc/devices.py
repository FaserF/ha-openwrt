# mypy: disable-error-code="attr-defined"
from __future__ import annotations

import json
import logging
import shlex

from ..base import ConnectedDevice
from .devices_extra import LuciRpcDevicesExtraMixin
from .exceptions import (
    LuciRpcAuthError,
    LuciRpcConnectionError,
    LuciRpcError,
    LuciRpcSslError,
    LuciRpcTimeoutError,
)

_LOGGER = logging.getLogger(__name__)


class LuciRpcDevicesMixin(LuciRpcDevicesExtraMixin):
    """Devices methods for LuciRpcClient."""

    async def get_dnsmasq_lease_configs(self) -> list[tuple[str, str | None]]:
        """Get dnsmasq lease files and domains from UCI config."""
        configs = []
        try:
            config = await self._rpc_call("uci", "get_all", ["dhcp"])
            if config and isinstance(config, dict):
                for _section, values in config.items():
                    if isinstance(values, dict) and values.get(".type") == "dnsmasq":
                        leasefile = values.get("leasefile") or "/tmp/dhcp.leases"
                        domain = values.get("domain")
                        configs.append((leasefile, domain))
        except Exception as err:
            _LOGGER.debug("get_dnsmasq_lease_configs failed: %s", err or type(err).__name__)
        if not configs:
            configs.append(("/tmp/dhcp.leases", None))
        return configs

    async def get_connected_devices(self) -> list[ConnectedDevice]:
        """Get connected devices by combining DHCP, ARP and wireless station info via sys.exec."""
        # Ensure mapping is available
        await self._get_wireless_mapping()
        devices: dict[str, ConnectedDevice] = {}

        # 1. DHCP Leases
        try:
            lease_configs = await self.get_dnsmasq_lease_configs()
            seen_leases = set()
            for leasefile, domain in lease_configs:
                leases_str = await self.execute_command(
                    f"cat {shlex.quote(leasefile)} 2>/dev/null"
                )
                if leases_str:
                    for line in leases_str.strip().split("\n"):
                        parts = line.split()
                        if len(parts) >= 4:
                            mac = parts[1].lower()
                            ip = parts[2]
                            if (mac, ip) in seen_leases:
                                continue
                            seen_leases.add((mac, ip))
                            hostname = parts[3] if parts[3] != "*" else ""
                            if hostname and domain and "." not in hostname:
                                hostname = f"{hostname}.{domain}"
                            devices[mac] = ConnectedDevice(
                                mac=mac,
                                ip=ip,
                                hostname=hostname,
                                connected=False,  # DHCP alone is not proof of connectivity
                                is_wireless=False,
                                connection_type="wired",
                            )
        except (
            LuciRpcTimeoutError,
            LuciRpcConnectionError,
            LuciRpcSslError,
            LuciRpcAuthError,
        ):
            raise
        except LuciRpcError as err:
            _LOGGER.debug("get_connected_devices failed: %s", err or type(err).__name__)

        # 2. ARP Neighbors
        try:
            result = await self._call("file", "read", {"path": "/proc/net/arp"})
            arp = result.get("data", "")
        except Exception:
            arp = ""

        if not arp:
            try:
                arp = await self.execute_command("cat /proc/net/arp 2>/dev/null")
            except Exception as err:
                _LOGGER.debug("get_connected_devices failed: %s", err or type(err).__name__)

        try:
            if arp:
                lines = arp.strip().split("\n")
                if len(lines) > 1:
                    for line in lines[1:]:
                        parts = line.split()
                        if len(parts) >= 4:
                            mac = parts[3].lower()
                            if not mac or mac == "00:00:00:00:00:00":
                                continue
                            if mac not in devices:
                                devices[mac] = ConnectedDevice(
                                    mac=mac,
                                    ip=parts[0],
                                    connected=False,  # Neighbors alone might be stale
                                    is_wireless=False,
                                    connection_type="wired",
                                )
        except (
            LuciRpcTimeoutError,
            LuciRpcConnectionError,
            LuciRpcSslError,
            LuciRpcAuthError,
        ):
            raise
        except LuciRpcError as err:
            _LOGGER.debug("get_connected_devices failed: %s", err or type(err).__name__)

        # 3. Wireless Clients (iwinfo station dump)
        try:
            # Get wireless interfaces first
            iw_out = await self.execute_command(
                "iwinfo 2>/dev/null | grep -E '^[a-z0-9_-]+' | awk '{print $1}'"
            )
            ifaces = set()
            if iw_out:
                ifaces.update(iw_out.strip().split())

            # Fallback: Discovery of all hostapd objects via ubus
            hostapd_list = await self.execute_command(
                "ubus list 'hostapd.*' 2>/dev/null"
            )
            if hostapd_list:
                for line in hostapd_list.splitlines():
                    if "." in line:
                        ifaces.add(line.split(".", 1)[1])

            # Additional common candidates if nothing found
            if not ifaces:
                ifaces.update(
                    {
                        "wlan0",
                        "wlan1",
                        "wlan0-1",
                        "wlan1-1",
                        "ra0",
                        "ra1",
                        "rax0",
                        "rax1",
                    }
                )

            for iface in ifaces:
                assoc_str = await self.execute_command(
                    f"ubus call iwinfo assoclist {shlex.quote(json.dumps({'device': iface}, separators=(',', ':')))} 2>/dev/null"
                )
                if assoc_str and assoc_str.strip().startswith("{"):
                    try:
                        assoc = json.loads(assoc_str).get("results", [])
                        for client in assoc:
                            mac = client.get("mac", "").lower()
                            if not mac:
                                continue
                            dev = devices.setdefault(
                                mac, ConnectedDevice(mac=mac, connected=True)
                            )
                            dev.connected = True
                            dev.is_wireless = True
                            dev.interface = iface
                            dev.signal = client.get("signal", 0)
                            dev.noise = client.get("noise", 0)
                            dev.rx_rate = self._get_assoc_rate(client, "rx")
                            dev.tx_rate = self._get_assoc_rate(client, "tx")

                            # Set connection type based on interface name
                            if "5g" in iface.lower():
                                dev.connection_type = "5GHz"
                            elif "2g" in iface.lower():
                                dev.connection_type = "2.4GHz"
                            else:
                                dev.connection_type = "wireless"
                    except Exception as err:
                        _LOGGER.debug("get_connected_devices failed: %s", err or type(err).__name__)
        except (
            LuciRpcTimeoutError,
            LuciRpcConnectionError,
            LuciRpcSslError,
            LuciRpcAuthError,
        ):
            raise
        except LuciRpcError:
            if (
                self.coordinator
                and self.coordinator.data
                and self.coordinator.data.all_connected_devices
            ):
                for prev_dev in self.coordinator.data.all_connected_devices:
                    if prev_dev.is_wireless and prev_dev.connected:
                        dev = devices.setdefault(
                            prev_dev.mac,
                            ConnectedDevice(
                                mac=prev_dev.mac,
                                ip=prev_dev.ip,
                                hostname=prev_dev.hostname,
                                connected=True,
                                is_wireless=True,
                                interface=prev_dev.interface,
                                connection_type=prev_dev.connection_type,
                                signal=prev_dev.signal,
                                noise=prev_dev.noise,
                                rx_rate=prev_dev.rx_rate,
                                tx_rate=prev_dev.tx_rate,
                            ),
                        )
                        dev.connected = True
                        dev.is_wireless = True
                        dev.interface = prev_dev.interface or dev.interface
                        dev.connection_type = (
                            prev_dev.connection_type or dev.connection_type
                        )
                        dev.signal = prev_dev.signal or dev.signal
                        dev.noise = prev_dev.noise or dev.noise
                        dev.rx_rate = prev_dev.rx_rate or dev.rx_rate
                        dev.tx_rate = prev_dev.tx_rate or dev.tx_rate

        # 4. Fallback: Discovery of all hostapd objects
        if self.packages.wireless is not False:
            try:
                cmd = "for obj in $(ubus list 'hostapd.*'); do echo \"$obj $(ubus call $obj get_clients 2>/dev/null)\"; done"
                stdout = await self.execute_command(cmd)
                if stdout:
                    for line in stdout.splitlines():
                        if not line.strip():
                            continue
                        parts = line.split(" ", 1)
                        if len(parts) < 2:
                            continue
                        obj_name, data_str = parts
                        iface_name = (
                            obj_name.split(".", 1)[1] if "." in obj_name else obj_name
                        )
                        try:
                            data = json.loads(data_str)
                            if data and isinstance(data, dict):
                                clients = data.get("clients")
                                if isinstance(clients, dict):
                                    for mac, info in clients.items():
                                        mac = mac.lower()
                                        if mac in devices:
                                            dev = devices[mac]
                                        else:
                                            dev = ConnectedDevice(
                                                mac=mac, connected=False
                                            )
                                            devices[mac] = dev

                                            dev.connected = True  # Wireless association

                                        dev.is_wireless = True
                                        # Map system interface name to UCI section if possible
                                        dev.interface = getattr(
                                            self, "_sys_to_uci", {}
                                        ).get(
                                            iface_name,
                                            iface_name,
                                        )
                                        if not dev.signal:
                                            dev.signal = info.get("signal", 0)

                                        bytes_data = info.get("bytes", {})
                                        if isinstance(bytes_data, dict):
                                            dev.rx_bytes = bytes_data.get("rx", 0)
                                            dev.tx_bytes = bytes_data.get("tx", 0)

                                        if not dev.rx_rate:
                                            dev.rx_rate = self._get_assoc_rate(
                                                info, "rx"
                                            )
                                        if not dev.tx_rate:
                                            dev.tx_rate = self._get_assoc_rate(
                                                info, "tx"
                                            )

                                        if "5g" in iface_name.lower():
                                            dev.connection_type = "5GHz"
                                        elif "2g" in iface_name.lower():
                                            dev.connection_type = "2.4GHz"
                                        elif not dev.connection_type:
                                            dev.connection_type = "wireless"
                        except (
                            json.JSONDecodeError,
                            KeyError,
                        ):
                            continue
            except LuciRpcError:
                if (
                    self.coordinator
                    and self.coordinator.data
                    and self.coordinator.data.all_connected_devices
                ):
                    for prev_dev in self.coordinator.data.all_connected_devices:
                        if prev_dev.is_wireless and prev_dev.connected:
                            dev = devices.setdefault(
                                prev_dev.mac,
                                ConnectedDevice(
                                    mac=prev_dev.mac,
                                    ip=prev_dev.ip,
                                    hostname=prev_dev.hostname,
                                    connected=True,
                                    is_wireless=True,
                                    interface=prev_dev.interface,
                                    connection_type=prev_dev.connection_type,
                                    signal=prev_dev.signal,
                                    noise=prev_dev.noise,
                                    rx_rate=prev_dev.rx_rate,
                                    tx_rate=prev_dev.tx_rate,
                                ),
                            )
                            dev.connected = True
                            dev.is_wireless = True
                            dev.interface = prev_dev.interface or dev.interface
                            dev.connection_type = (
                                prev_dev.connection_type or dev.connection_type
                            )
                            dev.signal = prev_dev.signal or dev.signal
                            dev.noise = prev_dev.noise or dev.noise
                            dev.rx_rate = prev_dev.rx_rate or dev.rx_rate
                            dev.tx_rate = prev_dev.tx_rate or dev.tx_rate

        # 5. Final refinement from IP neighbors (for states)
        try:
            active_states = ["REACHABLE", "DELAY", "PROBE", "PERMANENT"]
            if self.trust_stale_arp:
                active_states.append("STALE")
            neighbors = await self.get_ip_neighbors()
            for neigh in neighbors:
                mac = neigh.mac.lower()
                if mac in devices:
                    dev = devices[mac]

                    # Neighbors alone might be stale.
                    # For wireless devices, we only trust wireless association (Step 3/4).
                    # For wired devices (or unknown), we trust the neighbor state if enabled.
                    if not dev.is_wireless and neigh.state.upper() in active_states:
                        dev.connected = True

                    if not dev.neighbor_state:
                        dev.neighbor_state = neigh.state
                    if not dev.interface:
                        dev.interface = neigh.interface
                else:
                    is_active = neigh.state.upper() in active_states
                    devices[mac] = ConnectedDevice(
                        mac=mac,
                        ip=neigh.ip,
                        interface=neigh.interface,
                        is_wireless=False,
                        connected=is_active,
                        connection_type="wired",
                        neighbor_state=neigh.state,
                    )
        except (
            LuciRpcTimeoutError,
            LuciRpcConnectionError,
            LuciRpcSslError,
            LuciRpcAuthError,
        ):
            raise
        except Exception as err:
            _LOGGER.debug("get_connected_devices failed: %s", err or type(err).__name__)

        # 5. Supplemental source: Bridge FDB (Forwarding Database)
        if self.trust_bridge_fdb:
            await self._process_bridge_fdb(devices)

        return list(devices.values())
