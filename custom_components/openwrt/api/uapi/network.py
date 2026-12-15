# mypy: disable-error-code="attr-defined"
"""Network, DHCP, Wireless, and WireGuard methods for UapiClient."""

from __future__ import annotations

import logging
from typing import Any

from ..models import (
    ConnectedDevice,
    DhcpLease,
    NetworkInterface,
    UpnpMapping,
    WifiCredentials,
    WireGuardInterface,
    WireGuardPeer,
    WirelessInterface,
)

_LOGGER = logging.getLogger(__name__)


class UapiNetworkMixin:
    """Network, wireless, DHCP, and VPN methods for UapiClient."""

    async def get_network_interfaces(self) -> list[NetworkInterface]:
        """Get network interfaces from /network/interfaces."""
        data = await self._request_optional("GET", "/network/interfaces")
        if not isinstance(data, list):
            return []

        devices_data = await self._request_optional("GET", "/network/devices")
        mac_by_dev: dict[str, str] = {}
        if isinstance(devices_data, list):
            for dev in devices_data:
                if isinstance(dev, dict) and dev.get("name") and dev.get("macaddr"):
                    mac_by_dev[str(dev["name"])] = str(dev["macaddr"]).lower()

        interfaces: list[NetworkInterface] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            name = str(item.get("id") or "")
            if not name:
                continue
            runtime = item.get("runtime") or {}
            device = str(runtime.get("l3_device") or item.get("device") or "")

            ipv4 = ""
            v4_list = runtime.get("ipv4_address") or []
            if v4_list and isinstance(v4_list[0], dict):
                ipv4 = str(v4_list[0].get("address") or "")
            elif item.get("ipaddr"):
                ipv4 = str(item["ipaddr"])

            ipv6 = ""
            v6_list = runtime.get("ipv6_address") or []
            if v6_list and isinstance(v6_list[0], dict):
                ipv6 = str(v6_list[0].get("address") or "")

            dns_raw = item.get("dns") or []
            dns_servers = [str(d) for d in dns_raw] if isinstance(dns_raw, list) else []

            interfaces.append(
                NetworkInterface(
                    name=name,
                    up=bool(runtime.get("up", False)),
                    is_link_up=bool(runtime.get("available", runtime.get("up", False))),
                    mac_address=mac_by_dev.get(device, ""),
                    ipv4_address=ipv4,
                    ipv6_address=ipv6,
                    protocol=str(
                        runtime.get("effective_proto") or item.get("proto") or ""
                    ),
                    device=device,
                    dns_servers=dns_servers,
                    uptime=int(runtime.get("uptime") or 0),
                )
            )
        return interfaces

    async def get_wireless_interfaces(self) -> list[WirelessInterface]:
        """Get wireless interfaces from /wireless/interfaces and /wireless/devices."""
        ifaces_data = await self._request_optional("GET", "/wireless/interfaces")
        if not isinstance(ifaces_data, list):
            return []

        devices_data = await self._request_optional("GET", "/wireless/devices")
        radio_map: dict[str, dict[str, Any]] = {}
        if isinstance(devices_data, list):
            for dev in devices_data:
                if isinstance(dev, dict) and dev.get("id"):
                    radio_map[str(dev["id"])] = dev

        result: list[WirelessInterface] = []
        for item in ifaces_data:
            if not isinstance(item, dict):
                continue
            iface_id = str(item.get("id") or "")
            dev_list = item.get("device") or []
            radio_name = (
                str(dev_list[0])
                if isinstance(dev_list, list) and dev_list
                else str(dev_list or "")
            )
            radio = radio_map.get(radio_name, {})
            runtime = item.get("runtime") or {}

            iface_disabled = bool(item.get("disabled", False))
            radio_disabled = bool(radio.get("disabled", False))
            freq = runtime.get("frequency")
            channel = runtime.get("channel") or radio.get("channel") or 0
            try:
                channel_int = int(channel) if str(channel).isdigit() else 0
            except (TypeError, ValueError):
                channel_int = 0

            ifname = str(runtime.get("ifname") or iface_id)
            band = WirelessInterface._band_from_raw(
                str(freq or radio.get("band") or "")
            )

            result.append(
                WirelessInterface(
                    name=ifname,
                    section=iface_id,
                    ifname=ifname,
                    mac_address=str(runtime.get("bssid") or "").lower(),
                    ssid=str(item.get("ssid") or ""),
                    mode=str(item.get("mode") or ""),
                    channel=channel_int,
                    frequency=str(freq or ""),
                    signal=int(runtime.get("signal") or 0),
                    noise=int(runtime.get("noise") or 0),
                    encryption=str(item.get("encryption") or ""),
                    clients_count=int(runtime.get("assoclist_count") or 0),
                    enabled=not iface_disabled and not radio_disabled,
                    interface_enabled=not iface_disabled,
                    up=bool(runtime.get("ifname"))
                    and not iface_disabled
                    and not radio_disabled,
                    radio=radio_name,
                    radio_enabled=not radio_disabled,
                    htmode=str(radio.get("htmode") or ""),
                    txpower=int(
                        runtime.get("txpower_actual") or radio.get("txpower") or 0
                    ),
                    band=band,
                )
            )
        return result

    async def get_wifi_credentials(self) -> list[WifiCredentials]:
        """Get Wi-Fi SSID/encryption info (keys are write-only in uapi)."""
        ifaces_data = await self._request_optional("GET", "/wireless/interfaces")
        if not isinstance(ifaces_data, list):
            return []
        creds: list[WifiCredentials] = []
        for item in ifaces_data:
            if not isinstance(item, dict) or item.get("disabled"):
                continue
            ssid = item.get("ssid")
            if not ssid:
                continue
            creds.append(
                WifiCredentials(
                    iface=str(item.get("id") or ""),
                    ssid=str(ssid),
                    encryption=str(item.get("encryption") or ""),
                    key="",
                    hidden=bool(item.get("hidden", False)),
                )
            )
        return creds

    async def set_wireless_enabled(self, interface: str, enabled: bool) -> bool:
        """Enable or disable a wireless interface via PATCH /wireless/interfaces/{id}."""
        res = await self._request_optional(
            "PATCH",
            f"/wireless/interfaces/{interface}",
            json_data={"disabled": not enabled},
        )
        return res is not None

    async def set_radio_enabled(self, radio: str, enabled: bool) -> bool:
        """Enable or disable a wireless radio via PATCH /wireless/devices/{id}."""
        res = await self._request_optional(
            "PATCH",
            f"/wireless/devices/{radio}",
            json_data={"disabled": not enabled},
        )
        return res is not None

    async def get_dhcp_leases(self) -> list[DhcpLease]:
        """Get DHCPv4 and DHCPv6 leases from /dhcp/leases."""
        leases: list[DhcpLease] = []
        for family, suffix in (("v4", ""), ("v6", "?family=v6")):
            data = await self._request_optional("GET", f"/dhcp/leases{suffix}")
            if not isinstance(data, list):
                continue
            for item in data:
                if not isinstance(item, dict):
                    continue
                leases.append(
                    DhcpLease(
                        hostname=str(item.get("hostname") or ""),
                        mac=str(item.get("mac") or "").lower(),
                        ip=str(item.get("ip") or ""),
                        expires=int(item.get("expires_at") or 0),
                        type=family,
                        duid=str(item.get("duid") or ""),
                    )
                )
        return leases

    async def get_wireguard_interfaces(self) -> list[WireGuardInterface]:
        """Get WireGuard interfaces and peers."""
        ifaces_data = await self._request_optional("GET", "/network/interfaces")
        if not isinstance(ifaces_data, list):
            return []

        peers_data = await self._request_optional("GET", "/network/wireguard_peers")
        peers_by_iface: dict[str, list[WireGuardPeer]] = {}
        if isinstance(peers_data, list):
            for p in peers_data:
                if not isinstance(p, dict):
                    continue
                iface_name = str(p.get("interface") or "")
                runtime = p.get("runtime") or {}
                peers_by_iface.setdefault(iface_name, []).append(
                    WireGuardPeer(
                        public_key=str(p.get("public_key") or ""),
                        endpoint=str(
                            runtime.get("endpoint") or p.get("endpoint_host") or ""
                        ),
                        allowed_ips=[str(x) for x in (p.get("allowed_ips") or [])],
                        latest_handshake=int(runtime.get("latest_handshake") or 0),
                        transfer_rx=int(runtime.get("transfer_rx") or 0),
                        transfer_tx=int(runtime.get("transfer_tx") or 0),
                    )
                )

        wg_list: list[WireGuardInterface] = []
        for item in ifaces_data:
            if not isinstance(item, dict) or item.get("proto") != "wireguard":
                continue
            name = str(item.get("id") or "")
            wg_list.append(
                WireGuardInterface(
                    name=name,
                    enabled=not bool(item.get("disabled", False)),
                    listen_port=int(item.get("listen_port") or 0),
                    peers=peers_by_iface.get(name, []),
                )
            )
        return wg_list

    async def get_local_macs(self) -> set[str]:
        """Get MAC addresses of router network devices."""
        devices_data = await self._request_optional("GET", "/network/devices")
        macs: set[str] = set()
        if isinstance(devices_data, list):
            for dev in devices_data:
                if isinstance(dev, dict) and dev.get("macaddr"):
                    macs.add(str(dev["macaddr"]).lower())
        return macs

    async def get_local_ips(self) -> set[str]:
        """Get local IP addresses of router interfaces."""
        ips: set[str] = set()
        for iface in await self.get_network_interfaces():
            if iface.ipv4_address:
                ips.add(iface.ipv4_address)
            if iface.ipv6_address:
                ips.add(iface.ipv6_address)
        return ips

    async def get_connected_devices(self) -> list[ConnectedDevice]:
        """uapi does not expose ARP/NDP or per-station Wi-Fi client tables."""
        return []

    async def get_upnp_mappings(self) -> list[UpnpMapping]:
        """uapi does not expose UPnP runtime mappings."""
        return []
