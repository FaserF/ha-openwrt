# mypy: disable-error-code="attr-defined"
"""Ubus neighbor, DHCP lease, LLDP, and client-kick mixin."""

from __future__ import annotations

import contextlib
import ipaddress
import logging
import shlex

from ..base import DhcpLease, IpNeighbor, LldpNeighbor
from .exceptions import UbusError

_LOGGER = logging.getLogger(__name__)


class UbusDevicesNeighborsMixin:
    """Neighbor, lease, LLDP, and client-kick methods for UbusClient."""

    async def get_ip_neighbors(self) -> list[IpNeighbor]:
        """Get IP neighbor (ARP/NDP) table."""
        neighbors: list[IpNeighbor] = []

        # 1. Try ubus network.device status
        await self._get_neighbors_ubus(neighbors)

        # 2. Try file.exec ip neigh show (more complete on many systems)
        await self._get_neighbors_ip_neigh(neighbors)

        # 3. Fallback to /proc/net/arp via file.read (passive)
        if not neighbors:
            await self._get_neighbors_proc_arp(neighbors)

        return neighbors

    async def _get_neighbors_ubus(self, neighbors: list[IpNeighbor]) -> None:
        """Fetch neighbors using 'network.device status' ubus call."""
        with contextlib.suppress(Exception):
            status = await self._call("network.device", "status")
            if status and isinstance(status, dict):
                for dev_name, dev_info in status.items():
                    if not isinstance(dev_info, dict):
                        continue
                    for neigh in dev_info.get("neighbors", []):
                        mac = neigh.get("lladdr")
                        ip = neigh.get("address")
                        if mac and ip:
                            # Filter out IPv6 link-local addresses (fe80::/10)
                            with contextlib.suppress(ValueError):
                                ip_obj = ipaddress.ip_address(ip)
                                if ip_obj.version == 6 and ip_obj.is_link_local:
                                    continue

                            neighbors.append(
                                IpNeighbor(
                                    ip=ip,
                                    mac=mac.lower(),
                                    interface=dev_name,
                                    state=neigh.get("state", "REACHABLE"),
                                ),
                            )

    async def _get_neighbors_ip_neigh(self, neighbors: list[IpNeighbor]) -> None:
        """Fetch neighbors using 'ip neigh show' via file.exec."""
        existing_macs = {n.mac.lower() for n in neighbors}
        with contextlib.suppress(Exception):
            content = await self.execute_command("ip neigh show")
            if content:
                for line in content.strip().split("\n"):
                    neigh = self._parse_ip_neigh_line(line)
                    if neigh and neigh.mac.lower() not in existing_macs:
                        neighbors.append(neigh)
                        existing_macs.add(neigh.mac.lower())

    def _parse_ip_neigh_line(self, line: str) -> IpNeighbor | None:
        """Parse a single line from 'ip neigh show' output."""
        parts = line.split()
        if len(parts) < 4:
            return None

        ip = parts[0]

        # Filter out IPv6 link-local addresses (fe80::/10) as they can cause devices
        # to be falsely reported as home due to stale link-local neighbor entries.
        with contextlib.suppress(ValueError):
            ip_obj = ipaddress.ip_address(ip)
            if ip_obj.version == 6 and ip_obj.is_link_local:
                return None

        mac = ""
        interface = ""
        state = parts[-1]

        if "lladdr" in parts:
            idx = parts.index("lladdr")
            if len(parts) > idx + 1:
                mac = parts[idx + 1].upper()
        if "dev" in parts:
            idx = parts.index("dev")
            if len(parts) > idx + 1:
                interface = parts[idx + 1]

        if mac:
            return IpNeighbor(ip=ip, mac=mac, interface=interface, state=state)
        return None

    async def _get_neighbors_proc_arp(self, neighbors: list[IpNeighbor]) -> None:
        """Fetch neighbors from /proc/net/arp via file.read."""
        try:
            result = await self._call("file", "read", {"path": "/proc/net/arp"})
            content = result.get("data", "") if isinstance(result, dict) else ""
            if content:
                for line in content.strip().split("\n")[1:]:  # Skip header
                    parts = line.split()
                    if len(parts) >= 6:
                        neighbors.append(
                            IpNeighbor(
                                ip=parts[0],
                                mac=parts[3].upper(),
                                interface=parts[5],
                                state="REACHABLE",
                            ),
                        )
        except Exception as err:
            _LOGGER.debug(
                "file.read /proc/net/arp failed or denied (ACL may require '/proc/*/net/arp'): %s",
                err,
            )

    async def get_dnsmasq_lease_configs(self) -> list[tuple[str, str | None]]:
        """Get dnsmasq lease files and domains from UCI config."""
        configs = []
        try:
            config = await self._call("uci", "get", {"config": "dhcp"})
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

    async def get_dhcp_leases(self) -> list[DhcpLease]:
        """Get DHCP leases via ubus or file."""
        if self.dhcp_software == "none":
            return []

        leases: list[DhcpLease] = []

        # Try odhcpd via ubus
        if self.dhcp_software in ("auto", "odhcpd") and self.packages.dhcp is not False:
            from ..models.network import parse_odhcpd_leases

            try:
                # IPv4 leases
                result = await self._call("dhcp", "ipv4leases")
                leases.extend(parse_odhcpd_leases(result, "v4"))

                # IPv6 leases
                result_v6 = await self._call("dhcp", "ipv6leases")
                leases.extend(parse_odhcpd_leases(result_v6, "v6"))

                if leases and self.dhcp_software == "odhcpd":
                    return leases
            except UbusError:
                if self.dhcp_software == "odhcpd":
                    _LOGGER.debug("Requested odhcpd but 'dhcp' ubus object not found")
                    return []

        # Parse dnsmasq leases from lease files
        if self.dhcp_software in ("auto", "dnsmasq"):
            lease_configs = await self.get_dnsmasq_lease_configs()
            seen_leases = set()
            for leasefile, domain in lease_configs:
                content = ""
                with contextlib.suppress(UbusError):
                    # Priority 1: file.read (more robust/standard)
                    result = await self._call("file", "read", {"path": leasefile})
                    content = result.get("data", "")

                if not content:
                    with contextlib.suppress(Exception):
                        # Priority 2: file.exec (original fallback)
                        content = await self.execute_command(
                            f"cat {shlex.quote(leasefile)} 2>/dev/null",
                        )

                if content:
                    for line in content.strip().split("\n"):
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
                                    expires=int(parts[0]) if parts[0].isdigit() else 0,
                                    mac=mac,
                                    ip=ip,
                                    hostname=hostname,
                                ),
                            )
                elif self.dhcp_software == "dnsmasq":
                    _LOGGER.debug("Requested dnsmasq but could not read %s", leasefile)

        return leases

    async def get_lldp_neighbors(self) -> list[LldpNeighbor]:
        """Get LLDP neighbor information via ubus."""
        neighbors: list[LldpNeighbor] = []
        if self.packages.lldp is False:
            return neighbors

        try:
            # ubus call lldp show
            data = await self._call("lldp", "show")
            # Parse ubus lldp output structure
            interfaces = data.get("lldp", {}).get("interface", [])
            if isinstance(interfaces, list):
                for iface in interfaces:
                    name = iface.get("name")
                    neighs = iface.get("neighbor", [])
                    if isinstance(neighs, list):
                        for neigh in neighs:
                            neighbors.append(
                                LldpNeighbor(
                                    local_interface=name or "",
                                    neighbor_name=neigh.get("name", ""),
                                    neighbor_port=(
                                        neigh.get("port", {}).get("id", "")
                                        if isinstance(neigh.get("port"), dict)
                                        else ""
                                    ),
                                    neighbor_chassis=(
                                        neigh.get("chassis", {}).get(
                                            "id",
                                            "",
                                        )
                                        if isinstance(neigh.get("chassis"), dict)
                                        else ""
                                    ),
                                    neighbor_description=neigh.get("description", ""),
                                    neighbor_system_name=neigh.get("sysname", ""),
                                ),
                            )
        except Exception as err:
            _LOGGER.debug("Failed to get LLDP neighbors via ubus: %s", err)
        return neighbors

    async def kick_device(self, mac_address: str, interface: str) -> bool:
        """Kick a wireless device from the network using hostapd via direct ubus call."""
        try:
            await self._call(
                f"hostapd.{interface}",
                "del_client",
                {"addr": mac_address, "reason": 5, "deauth": True, "ban_time": 60000},
            )
            return True
        except Exception as err:
            _LOGGER.debug(
                "Failed to kick device via hostapd ubus direct call: %s. Trying fallback.",
                err,
            )
            return await super().kick_device(mac_address, interface)
