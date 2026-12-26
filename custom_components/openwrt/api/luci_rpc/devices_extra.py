# mypy: disable-error-code="attr-defined"
"""Bridge FDB, DHCP lease, kick, and local address mixin for LuciRpcClient."""

from __future__ import annotations

import json
import logging
import shlex

from ..base import ConnectedDevice, DhcpLease
from .exceptions import (
    LuciRpcAuthError,
    LuciRpcConnectionError,
    LuciRpcError,
    LuciRpcSslError,
    LuciRpcTimeoutError,
)

_LOGGER = logging.getLogger(__name__)


class LuciRpcDevicesExtraMixin:
    """Supplemental device discovery and local address helpers for LuciRpcClient."""

    async def _process_bridge_fdb(self, devices: dict[str, ConnectedDevice]) -> None:
        """Fetch and merge bridge FDB (forwarding database) information via LuCI RPC."""
        try:
            # 1. Fetch all network devices
            dev_status_str = await self.execute_command(
                "ubus call network.device status 2>/dev/null"
            )
            if not dev_status_str or not dev_status_str.strip().startswith("{"):
                return

            device_status = json.loads(dev_status_str)

            # 2. For each active device, fetch its FDB
            for dev_name, dev_info in device_status.items():
                if not dev_info.get("up"):
                    continue

                try:
                    fdb_str = await self.execute_command(
                        f"ubus call network.device fdb {shlex.quote(json.dumps({'name': dev_name}, separators=(',', ':')))} 2>/dev/null"
                    )
                    if fdb_str and fdb_str.strip().startswith("["):
                        fdb = json.loads(fdb_str)
                        for entry in fdb:
                            mac = entry.get("mac", "").lower()
                            if mac not in devices:
                                continue

                            dev = devices[mac]
                            port = entry.get("port", "")
                            if port:
                                dev.port = port
                                dev.fdb_age = entry.get("age")
                                if dev.fdb_age is None or dev.fdb_age < 60:
                                    dev.connected = (
                                        True  # Seen on a physical port recently
                                    )
                                if not dev.is_wireless and not dev.interface:
                                    dev.interface = dev_name
                except (
                    LuciRpcTimeoutError,
                    LuciRpcConnectionError,
                    LuciRpcSslError,
                    LuciRpcAuthError,
                ):
                    raise
                except Exception:
                    continue
        except (
            LuciRpcTimeoutError,
            LuciRpcConnectionError,
            LuciRpcSslError,
            LuciRpcAuthError,
        ):
            raise
        except Exception as err:
            _LOGGER.debug("Failed to fetch bridge FDB via LuCI RPC: %s", err)

    async def kick_device(self, mac_address: str, interface: str) -> bool:
        """Kick a device, mapping UCI section back to system name if needed."""
        sys_iface = getattr(self, "_uci_to_sys", {}).get(interface, interface)
        try:
            await self._rpc_call(
                "ubus",
                "call",
                [
                    f"hostapd.{sys_iface}",
                    "del_client",
                    {
                        "addr": mac_address,
                        "reason": 5,
                        "deauth": True,
                        "ban_time": 60000,
                    },
                ],
            )
            return True
        except Exception as err:
            _LOGGER.debug(
                "Failed to kick device via LuCI RPC ubus call: %s. Trying fallback.",
                err,
            )
            return await super().kick_device(mac_address, sys_iface)

    async def get_dhcp_leases(self) -> list[DhcpLease]:
        """Get DHCP leases via LuCI RPC."""
        if self.dhcp_software == "none":
            return []

        leases: list[DhcpLease] = []

        # Try odhcpd via ubus call over sys.exec if enabled
        if self.dhcp_software in ("auto", "odhcpd") and self.packages.dhcp is not False:
            try:
                stdout = await self._rpc_call(
                    "sys",
                    "exec",
                    ["ubus call dhcp ipv4leases 2>/dev/null"],
                )
                if stdout and stdout.strip().startswith("{"):
                    from ..models.network import parse_odhcpd_leases

                    leases.extend(parse_odhcpd_leases(json.loads(stdout), "v4"))
                    if leases and self.dhcp_software == "odhcpd":
                        return leases
            except Exception:  # noqa: BLE001
                if self.dhcp_software == "odhcpd":
                    _LOGGER.debug(
                        "Requested odhcpd but 'ubus call dhcp' failed via LuCI RPC",
                    )
                    return []

        # Parse dnsmasq leases from lease files
        if (
            self.dhcp_software in ("auto", "dnsmasq")
            and self.packages.dhcp is not False
        ):
            try:
                lease_configs = await self.get_dnsmasq_lease_configs()
                seen_leases = set()
                for leasefile, domain in lease_configs:
                    leases_str = await self._rpc_call(
                        "sys",
                        "exec",
                        [f"cat {shlex.quote(leasefile)} 2>/dev/null"],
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
                                leases.append(
                                    DhcpLease(
                                        expires=int(parts[0])
                                        if parts[0].isdigit()
                                        else 0,
                                        mac=mac,
                                        ip=ip,
                                        hostname=hostname,
                                    ),
                                )
            except LuciRpcError:
                if self.dhcp_software == "dnsmasq":
                    _LOGGER.debug(
                        "Requested dnsmasq but reading leases failed via LuCI RPC",
                    )

        return leases

    async def get_local_macs(self) -> set[str]:
        """Get all MAC addresses belonging to the router's physical and virtual interfaces."""
        macs = set()
        try:
            status_str = await self._rpc_call(
                "sys",
                "exec",
                ["ubus call network.device status 2>/dev/null"],
            )
            if status_str and status_str.strip().startswith("{"):
                status = json.loads(status_str)
                if status and isinstance(status, dict):
                    for dev_info in status.values():
                        if isinstance(dev_info, dict) and (
                            mac := dev_info.get("macaddr")
                        ):
                            macs.add(mac.lower())
        except Exception as err:
            _LOGGER.debug("get_local_macs failed: %s", err or type(err).__name__)
        return macs

    async def get_local_ips(self) -> set[str]:
        """Get all IP addresses belonging to the router."""
        ips = set()
        try:
            dump_str = await self._rpc_call(
                "sys",
                "exec",
                ["ubus call network.interface dump 2>/dev/null"],
            )
            if dump_str and dump_str.strip().startswith("{"):
                dump = json.loads(dump_str)
                if (
                    dump
                    and isinstance(dump, dict)
                    and (ifaces := dump.get("interface"))
                ):
                    for iface in ifaces:
                        if not isinstance(iface, dict):
                            continue
                        # IPv4
                        for addr in iface.get("ipv4-address", []):
                            if (
                                isinstance(addr, dict)
                                and (address := addr.get("address"))
                                and address not in ips
                            ):
                                ips.add(address)
                        # IPv6
                        for addr in iface.get("ipv6-address", []):
                            if (
                                isinstance(addr, dict)
                                and (address := addr.get("address"))
                                and address not in ips
                            ):
                                ips.add(address)
        except Exception as err:
            _LOGGER.debug("get_local_ips failed: %s", err or type(err).__name__)
        return ips
