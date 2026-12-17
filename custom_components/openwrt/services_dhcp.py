"""Static DHCP lease actions: the dnsmasq `host` sections of /etc/config/dhcp."""

from __future__ import annotations

import ipaddress
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from typing import Any

import voluptuous as vol
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.service import async_register_admin_service

from .api.base import OpenWrtClient
from .api.models import StaticLease
from .const import (
    DATA_CLIENT,
    DOMAIN,
    SERVICE_ADD_STATIC_LEASE,
    SERVICE_DELETE_STATIC_LEASE,
    SERVICE_LIST_STATIC_LEASES,
    SERVICE_SET_STATIC_LEASE,
)

_LOGGER = logging.getLogger(__name__)

DHCP_CONFIG = "dhcp"
_MAC = re.compile(r"^([0-9a-f]{2}:){5}[0-9a-f]{2}$")
_HOSTNAME = re.compile(r"^(?!-)[A-Za-z0-9-]{1,63}(?<!-)$")
# dnsmasq: seconds, or minutes/hours/days/weeks with a unit, or infinite
_LEASETIME = re.compile(r"^(infinite|\d+[mhdw]?)$")

_MAC_FIELD = vol.Any(cv.string, [cv.string])
_LEASE_FIELDS = {
    vol.Required("mac"): _MAC_FIELD,
    vol.Required("ip"): cv.string,
    vol.Optional("name"): cv.string,
    vol.Optional("id"): cv.string,
    vol.Optional("dns"): cv.boolean,
    vol.Optional("leasetime"): cv.string,
}
# The first two actions took `entry_id`, which stays accepted next to `config_entry_id`.
_LEGACY_ENTRY = {
    vol.Exclusive("config_entry_id", "entry"): cv.string,
    vol.Exclusive("entry_id", "entry"): cv.string,
}
_has_entry = cv.has_at_least_one_key("config_entry_id", "entry_id")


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


def _client(call: ServiceCall) -> OpenWrtClient:
    """Return the client of the targeted config entry."""
    if "entry_id" in call.data:
        _LOGGER.warning("The entry_id field is deprecated, use config_entry_id")
    entry_id = call.data.get("config_entry_id") or call.data["entry_id"]
    data = call.hass.data.get(DOMAIN, {}).get(entry_id)
    if not isinstance(data, dict) or DATA_CLIENT not in data:
        raise _invalid("entry_not_found", config_entry_id=entry_id)
    client: OpenWrtClient = data[DATA_CLIENT]
    return client


def _macs(value: str | list[str]) -> list[str]:
    """Normalise MAC addresses to lowercase aa:bb:cc:dd:ee:ff, without duplicates."""
    macs: list[str] = []
    for item in [value] if isinstance(value, str) else value:
        mac = dr.format_mac(item)
        if not _MAC.match(mac):
            raise _invalid("invalid_mac", mac=item)
        if mac not in macs:
            macs.append(mac)
    return macs


async def _read(client: OpenWrtClient, config: str = DHCP_CONFIG) -> dict[str, Any]:
    try:
        return await client.uci_get_all(config)
    except Exception as err:
        raise _router_error("router_error", err) from err


def _hosts(sections: dict[str, Any]) -> dict[str, StaticLease]:
    return {
        sid: StaticLease.from_uci(sid, values)
        for sid, values in sorted(
            sections.items(), key=lambda item: item[1].get(".index", 0)
        )
        if values.get(".type") == "host"
    }


async def _apply(client: OpenWrtClient, change: Callable[[], Awaitable[None]]) -> None:
    """Make a change, commit it, then reload dnsmasq.

    A failure before the commit reverts the staged changes.
    """
    try:
        await change()
        await client.uci_commit(DHCP_CONFIG)
    except Exception as err:
        try:
            await client.uci_revert(DHCP_CONFIG)
        except Exception as revert_err:
            _LOGGER.warning("Could not revert the dhcp config: %s", revert_err)
        raise _router_error("router_error", err) from err
    try:
        await client.service_reload("dnsmasq")
    except Exception as err:
        raise _router_error("reload_failed", err) from err


async def _lease_items(
    client: OpenWrtClient, hosts: dict[str, StaticLease]
) -> list[Any]:
    """Describe the leases, each joined by MAC with its live DHCP lease."""
    try:
        live = {
            lease.mac.lower(): lease
            for lease in await client.get_dhcp_leases()
            if lease.type == "v4"
        }
    except Exception as err:
        raise _router_error("router_error", err) from err
    items = []
    for lease in hosts.values():
        current = next((live[mac] for mac in lease.macs if mac in live), None)
        items.append(
            {
                **asdict(lease),
                "active": None
                if current is None
                else {
                    "ip": current.ip,
                    "hostname": current.hostname,
                    "expires": current.expires or None,
                },
            }
        )
    return items


def _lan_pool(network: dict[str, Any], lan: dict[str, Any]) -> dict[str, str]:
    """Subnet and DHCP pool of the lan interface; empty when it has no static IPv4."""
    iface = network.get("lan", {})
    address = iface.get("ipaddr")
    if isinstance(address, list):
        address = address[0] if address else None
    if not address:
        return {}
    try:
        if "/" not in address:
            address = f"{address}/{iface.get('netmask', '255.255.255.0')}"
        net = ipaddress.ip_interface(address).network
        start = net.network_address + int(lan.get("start", 100))
        end = min(start + int(lan.get("limit", 150)) - 1, net.broadcast_address - 1)
    except ValueError:
        return {}
    return {"subnet": str(net), "pool_start": str(start), "pool_end": str(end)}


async def _handle_list(call: ServiceCall) -> ServiceResponse:
    """Return the DHCP server state and its static leases."""
    client = _client(call)
    sections = await _read(client)
    lan = next(
        (
            values
            for values in sections.values()
            if values.get(".type") == "dhcp" and values.get("interface") == "lan"
        ),
        None,
    )
    has_dnsmasq = any(values.get(".type") == "dnsmasq" for values in sections.values())
    enabled = has_dnsmasq and not (lan and lan.get("ignore") == "1")
    dhcp: dict[str, Any] = {
        "enabled": enabled,
        "subnet": None,
        "pool_start": None,
        "pool_end": None,
    }
    if not enabled:
        return {"dhcp": dhcp, "leases": []}
    if lan:
        dhcp.update(_lan_pool(await _read(client, "network"), lan))
    return {"dhcp": dhcp, "leases": await _lease_items(client, _hosts(sections))}


async def _handle_set(call: ServiceCall) -> ServiceResponse:
    """Create a static lease, or update the one with this id or sharing a MAC."""
    data = call.data
    client = _client(call)
    macs = _macs(data["mac"])
    ip, name, leasetime = data["ip"], data.get("name"), data.get("leasetime")
    try:
        ipaddress.IPv4Address(ip)
    except ValueError as err:
        raise _invalid("invalid_ip", ip=ip) from err
    if name and not _HOSTNAME.match(name):
        raise _invalid("invalid_hostname", name=name)
    if leasetime and not _LEASETIME.match(leasetime):
        raise _invalid("invalid_leasetime", leasetime=leasetime)

    hosts = _hosts(await _read(client))
    if lease_id := data.get("id"):
        if lease_id not in hosts:
            raise _invalid("lease_not_found", id=lease_id)
        target = lease_id
    else:
        target = next(
            (sid for sid, host in hosts.items() if set(macs) & set(host.macs)), None
        )
    for sid, host in hosts.items():
        if sid == target:
            continue
        if clash := set(macs) & set(host.macs):
            raise _invalid("mac_in_use", mac=sorted(clash)[0], id=sid)
        if host.ip == ip:
            raise _invalid("ip_in_use", ip=ip, id=sid)

    # A single MAC that is already one of the host's keeps its other MACs: pass a list to replace them.
    if target and isinstance(data["mac"], str) and macs[0] in hosts[target].macs:
        macs = hosts[target].macs
    values: dict[str, Any] = {"mac": " ".join(macs), "ip": ip}
    if name:
        values["name"] = name
    if (dns := data.get("dns")) is not None:
        values["dns"] = "1" if dns else "0"
    if leasetime:
        values["leasetime"] = leasetime

    async def change() -> None:
        if target:
            await client.uci_set(DHCP_CONFIG, target, values)
        else:
            await client.uci_add(DHCP_CONFIG, "host", values)

    await _apply(client, change)
    if not call.return_response:
        return None
    # The id of a new section may differ after the commit, so find it by MAC.
    items = await _lease_items(client, _hosts(await _read(client)))
    return {
        "lease": next((i for i in items if set(macs) & set(i["macs"])), None),
    }


async def _handle_add(call: ServiceCall) -> ServiceResponse:
    """Deprecated alias of set_static_lease."""
    _LOGGER.warning(
        "%s.%s is deprecated, use %s.%s",
        DOMAIN,
        SERVICE_ADD_STATIC_LEASE,
        DOMAIN,
        SERVICE_SET_STATIC_LEASE,
    )
    return await _handle_set(call)


async def _handle_delete(call: ServiceCall) -> None:
    """Delete the static lease with this id, or every one sharing a MAC."""
    data = call.data
    client = _client(call)
    hosts = _hosts(await _read(client))
    if lease_id := data.get("id"):
        if lease_id not in hosts:
            raise _invalid("lease_not_found", id=lease_id)
        ids = [lease_id]
    else:
        macs = set(_macs(data["mac"]))
        ids = [sid for sid, host in hosts.items() if macs & set(host.macs)]
        if not ids:
            return  # as before: nothing reserved for that MAC, nothing to do

    async def change() -> None:
        for sid in ids:
            await client.uci_delete(DHCP_CONFIG, sid)

    await _apply(client, change)


def register_dhcp_services(hass: HomeAssistant) -> None:
    """Register the static lease actions, which only administrators may call."""
    entry = {vol.Required("config_entry_id"): cv.string}
    actions: tuple[tuple[str, Any, Any, SupportsResponse], ...] = (
        (
            SERVICE_LIST_STATIC_LEASES,
            _handle_list,
            vol.Schema(entry),
            SupportsResponse.ONLY,
        ),
        (
            SERVICE_SET_STATIC_LEASE,
            _handle_set,
            vol.Schema({**entry, **_LEASE_FIELDS}),
            SupportsResponse.OPTIONAL,
        ),
        (
            SERVICE_ADD_STATIC_LEASE,
            _handle_add,
            vol.All(vol.Schema({**_LEGACY_ENTRY, **_LEASE_FIELDS}), _has_entry),
            SupportsResponse.OPTIONAL,
        ),
        (
            SERVICE_DELETE_STATIC_LEASE,
            _handle_delete,
            vol.All(
                vol.Schema(
                    {
                        **_LEGACY_ENTRY,
                        vol.Exclusive("mac", "lease"): _MAC_FIELD,
                        vol.Exclusive("id", "lease"): cv.string,
                    }
                ),
                _has_entry,
                cv.has_at_least_one_key("mac", "id"),
            ),
            SupportsResponse.NONE,
        ),
    )
    for name, handler, schema, supports_response in actions:
        async_register_admin_service(
            hass,
            DOMAIN,
            name,
            handler,
            schema=schema,
            supports_response=supports_response,
        )
