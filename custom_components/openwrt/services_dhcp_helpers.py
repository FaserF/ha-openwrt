"""Validation and subnet helpers for OpenWrt static DHCP lease services."""

from __future__ import annotations

import ipaddress
import logging
import re
from typing import Any

from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr

from .api.base import OpenWrtClient
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

DHCP_CONFIG = "dhcp"
_MAC = re.compile(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}")
# As LuCI: dot-separated labels, each starting with a letter, digit or underscore
_LABEL = r"[A-Za-z0-9_](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_HOSTNAME = re.compile(rf"{_LABEL}(?:\.{_LABEL})*")
# What dnsmasq reads in a dhcp-host line as something other than a name
_NOT_A_NAME = re.compile(
    r"ignore|infinite|[0-9]+[wdhms]?|[0-9]+(?:\.[0-9]+){3}", re.IGNORECASE
)
# dnsmasq: seconds, or minutes/hours/days/weeks with a unit, or infinite
_LEASETIME = re.compile(r"infinite|[0-9]+[mhdw]?")


def _invalid(key: str, **placeholders: str) -> ServiceValidationError:
    return ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders=placeholders,
    )


def _router_error(key: str, err: Exception) -> HomeAssistantError:
    return HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders={"error": str(err)},
    )


def _macs(value: str | list[str]) -> list[str]:
    """Normalise MAC addresses to lowercase aa:bb:cc:dd:ee:ff, without duplicates."""
    items = [value] if isinstance(value, str) else value
    if not items:
        raise _invalid("no_mac")
    macs: list[str] = []
    for item in items:
        mac = dr.format_mac(item.strip())
        if not _MAC.fullmatch(mac):
            raise _invalid("invalid_mac", mac=item)
        if mac not in macs:
            macs.append(mac)
    return macs


def _ipv4(value: str) -> str:
    """Return a unicast IPv4 address a device can be given, else raise."""
    ip = value.strip()
    try:
        address = ipaddress.IPv4Address(ip)
    except ValueError as err:
        raise _invalid("invalid_ip", ip=value) from err
    if (
        address.is_unspecified
        or address.is_loopback
        or address.is_multicast
        or address.is_link_local
        or address.is_reserved
    ):
        raise _invalid("invalid_ip", ip=ip)
    return ip


def _check_hostname(name: str) -> None:
    """Raise unless dnsmasq and LuCI take this for a hostname."""
    if len(name) > 253 or not _HOSTNAME.fullmatch(name):
        raise _invalid("invalid_hostname", name=name)
    if _NOT_A_NAME.fullmatch(name):
        raise _invalid("reserved_hostname", name=name)


async def _read(client: OpenWrtClient, config: str = DHCP_CONFIG) -> dict[str, Any]:
    try:
        return await client.uci_get_all(config)
    except Exception as err:
        raise _router_error("router_error", err) from err


def _subnet(network: dict[str, Any], interface: str) -> ipaddress.IPv4Network | None:
    """The static IPv4 network of an interface, from its ipaddr (CIDR, or with a
    netmask; the first of a list). None when it has no such address."""
    iface = network.get(interface, {})
    address = iface.get("ipaddr")
    if isinstance(address, list):
        address = address[0] if address else None
    if not address:
        return None
    if "/" not in address:
        if not iface.get("netmask"):
            return None
        address = f"{address}/{iface['netmask']}"
    try:
        net = ipaddress.ip_interface(address).network
    except ValueError:
        return None
    return net if isinstance(net, ipaddress.IPv4Network) else None


def _lan_pool(network: dict[str, Any], lan: dict[str, Any]) -> dict[str, str]:
    """Subnet and DHCP pool of the lan interface; empty when it has no static IPv4."""
    if (net := _subnet(network, "lan")) is None:
        return {}
    try:
        start = net.network_address + int(lan.get("start", 100))
        end = min(start + int(lan.get("limit", 150)) - 1, net.broadcast_address - 1)
    except ValueError:
        return {}
    return {"subnet": str(net), "pool_start": str(start), "pool_end": str(end)}


async def _check_pools(
    client: OpenWrtClient, sections: dict[str, Any], ip: str
) -> None:
    """Refuse an IP that no DHCP pool's network holds: dnsmasq would ignore it.

    Missing information never blocks: no pool, a pool whose interface has no static
    address (it gets one by DHCP), or a network config that cannot be read.
    """
    pools = [
        values.get("interface") or sid
        for sid, values in sections.items()
        if values.get(".type") == "dhcp" and values.get("ignore") != "1"
    ]
    if not pools:
        return
    try:
        network = await _read(client, "network")
    except HomeAssistantError as err:
        _LOGGER.debug("Could not read the network config, IP not checked: %s", err)
        return
    subnets = [_subnet(network, interface) for interface in pools]
    address = ipaddress.IPv4Address(ip)
    if None not in subnets and not any(address in net for net in subnets if net):
        raise _invalid("ip_outside_pools", ip=ip)
