"""Static DHCP lease actions: the dnsmasq `host` sections of /etc/config/dhcp.

A reservation is identified by its MAC addresses, never by its UCI section id: the
id of an anonymous section is rebuilt from its position whenever the file is
parsed, so it moves as soon as an earlier section is added or removed.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import re
import time
import weakref
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field, replace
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
from homeassistant.helpers.service import (
    async_get_config_entry,
    async_register_admin_service,
)

from .api.base import OpenWrtClient
from .api.models import DhcpLease, StaticLease
from .const import (
    DATA_CLIENT,
    DOMAIN,
    SERVICE_ADD_STATIC_LEASE,
    SERVICE_DELETE_STATIC_LEASE,
    SERVICE_LIST_STATIC_LEASES,
    SERVICE_SET_STATIC_LEASE,
)
from .helpers import parse_uci_bool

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


@dataclass
class _Guard:
    """What the actions share per router: a lock, and the reloads still to do."""

    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    # In memory only: a reload of the config entry or a restart forgets it
    pending_reload: tuple[str, ...] = ()


_GUARDS: weakref.WeakKeyDictionary[OpenWrtClient, _Guard] = weakref.WeakKeyDictionary()


def _guard(client: OpenWrtClient) -> _Guard:
    if (guard := _GUARDS.get(client)) is None:
        guard = _GUARDS[client] = _Guard()
    return guard


def entry_lock(client: OpenWrtClient) -> asyncio.Lock:
    """The lock that serialises the changes to one router, from read to reload."""
    return _guard(client).lock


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
    """Return the client of the targeted, loaded config entry."""
    if "entry_id" in call.data:
        _LOGGER.warning("The entry_id field is deprecated, use config_entry_id")
    entry_id = call.data.get("config_entry_id") or call.data["entry_id"]
    entry = async_get_config_entry(call.hass, DOMAIN, entry_id)
    client: OpenWrtClient = call.hass.data[DOMAIN][entry.entry_id][DATA_CLIENT]
    return client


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


def _hosts(sections: dict[str, Any]) -> dict[str, StaticLease]:
    """The static leases by UCI section id, in file order. Ids stay in here."""
    return {
        sid: StaticLease.from_uci(values)
        for sid, values in sorted(
            sections.items(), key=lambda item: item[1].get(".index", 0)
        )
        if values.get(".type") == "host"
    }


def _odhcpd_main(sections: dict[str, Any]) -> bool:
    return any(
        v.get(".type") == "odhcpd" and parse_uci_bool(v.get("maindhcp"))
        for v in sections.values()
    )


def _editable(lease: StaticLease) -> bool:
    """A lease is edited and deleted by MAC address, so it needs plain ones only."""
    return bool(lease.macs) and all(_MAC.fullmatch(m) for m in lease.macs)


def _matching(hosts: dict[str, StaticLease], macs: list[str]) -> list[str]:
    """The ids of the leases that share a MAC address; none may be a non-editable one."""
    sids = []
    for sid, host in hosts.items():
        if shared := set(macs) & set(host.macs):
            if not _editable(host):
                raise _invalid("lease_not_editable", mac=sorted(shared)[0])
            sids.append(sid)
    return sids


async def _revert(client: OpenWrtClient) -> None:
    try:
        await client.uci_revert(DHCP_CONFIG)
    except Exception as err:
        _LOGGER.warning("Could not revert the dhcp config: %s", err)


async def _reload(client: OpenWrtClient) -> None:
    """Reload the init scripts that are due, in turn.

    One that is done is dropped from the pending ones; a failure or a cancellation
    leaves it, and the ones after it, pending.
    """
    guard = _guard(client)
    for service in guard.pending_reload:
        try:
            await client.service_reload(service)
        except Exception as err:
            raise _router_error("reload_failed", err) from err
        guard.pending_reload = tuple(s for s in guard.pending_reload if s != service)


async def _retry_reload(client: OpenWrtClient) -> None:
    """Redo the reload that did not finish after an earlier change, if any."""
    if _guard(client).pending_reload:
        await _reload(client)


async def _begin(client: OpenWrtClient) -> dict[str, Any]:
    """Start a change under entry_lock: read the dhcp config, unless it is not clean.

    A commit and a revert act on the whole config, so nothing may be written (or even
    compared with) while it has staged changes, such as a write that was interrupted.
    The read shows those changes as if they were saved. Over ubus only the changes of
    this client's own rpcd session are visible; over SSH and LuCI RPC all are.
    """
    try:
        staged = await client.uci_changes(DHCP_CONFIG)
    except Exception as err:
        raise _router_error("router_error", err) from err
    if staged:
        raise _invalid("staged_changes")
    return await _read(client)


async def _apply(
    client: OpenWrtClient,
    change: Callable[[], Awaitable[None]],
    services: tuple[str, ...],
) -> None:
    """Make a change, commit it, then reload these init scripts.

    The caller holds entry_lock(client) and started with _begin. A failure or a
    cancellation before the commit reverts. The reload is pending from just before
    the commit until it is done, so a commit that may have gone through, a failed
    reload or a cancelled one is retried by the next change.
    """
    guard = _guard(client)
    try:
        await change()
        guard.pending_reload = tuple(dict.fromkeys((*guard.pending_reload, *services)))
        await client.uci_commit(DHCP_CONFIG)
    except (Exception, asyncio.CancelledError) as err:
        # Hold entry_lock until rollback finishes even if cancelled repeatedly.
        revert_task = asyncio.create_task(_revert(client))
        cancelled: asyncio.CancelledError | None = (
            err if isinstance(err, asyncio.CancelledError) else None
        )
        while not revert_task.done():
            try:
                await asyncio.shield(revert_task)
            except asyncio.CancelledError as cancel_err:
                cancelled = cancelled or cancel_err
        if cancelled is not None:
            raise cancelled
        raise _router_error("router_error", err) from err
    await _reload(client)


async def _apply_lease_change(
    client: OpenWrtClient,
    sections: dict[str, Any],
    change: Callable[[], Awaitable[None]],
) -> None:
    """Apply a static lease change. dnsmasq also serves the names of the leases and
    reads them even when odhcpd is the main DHCP server, so it reloads either way."""
    odhcpd = ("odhcpd",) if _odhcpd_main(sections) else ()
    await _apply(client, change, (*odhcpd, "dnsmasq"))


def _epoch(expires: int) -> int | None:
    """Seconds since the epoch at which a lease ends, whichever source gave it.

    dnsmasq lease files and the uapi hold the epoch (0 for an infinite lease), while
    the odhcpd ubus object holds the seconds left. A lease of over 31 years does not
    exist, so a value past 10**9 is an epoch.
    """
    if not expires:
        return None
    return expires if expires > 10**9 else int(time.time()) + expires


def _describe(lease: StaticLease, current: DhcpLease | None) -> dict[str, Any]:
    """A lease as the actions return it."""
    return {
        **asdict(lease),
        "editable": _editable(lease),
        "active": None
        if current is None
        else {
            "ip": current.ip,
            "hostname": current.hostname,
            "expires": _epoch(current.expires),
        },
    }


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
    return [
        _describe(lease, next((live[mac] for mac in lease.macs if mac in live), None))
        for lease in hosts.values()
    ]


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


async def _handle_list(call: ServiceCall) -> ServiceResponse:
    """Return the DHCP server state and the static leases."""
    client = _client(call)
    sections = await _read(client)
    values = sections.values()
    lan = next(
        (v for v in values if v.get(".type") == "dhcp" and v.get("interface") == "lan"),
        None,
    )
    serves_dhcp = _odhcpd_main(sections) or any(
        v.get(".type") == "dnsmasq" for v in values
    )
    # Informational: another interface can serve DHCP while lan does not
    enabled = serves_dhcp and not (lan and lan.get("ignore") == "1")
    dhcp: dict[str, Any] = {
        "enabled": enabled,
        "subnet": None,
        "pool_start": None,
        "pool_end": None,
    }
    if enabled and lan:
        try:
            dhcp.update(_lan_pool(await _read(client, "network"), lan))
        except HomeAssistantError as err:
            _LOGGER.debug("Could not read the lan network, no pool shown: %s", err)
    return {"dhcp": dhcp, "leases": await _lease_items(client, _hosts(sections))}


async def _handle_set(call: ServiceCall) -> ServiceResponse:
    """Create the static lease for these MAC addresses, or update the one sharing any."""
    data = call.data
    client = _client(call)
    macs = _macs(data["mac"])
    ip = _ipv4(data["ip"])
    name = (data.get("name") or "").strip()
    leasetime = (data.get("leasetime") or "").strip()
    if name:
        _check_hostname(name)
    if leasetime and not _LEASETIME.fullmatch(leasetime):
        raise _invalid("invalid_leasetime", leasetime=leasetime)

    async with entry_lock(client):
        sections = await _begin(client)
        hosts = _hosts(sections)
        matches = _matching(hosts, macs)
        target = matches[0] if matches else None
        for sid, host in hosts.items():
            if sid == target:
                continue
            if clash := set(macs) & set(host.macs):
                raise _invalid("mac_in_use", mac=sorted(clash)[0])
            if host.ip == ip:
                raise _invalid("ip_in_use", ip=ip)

        old = hosts.get(target) if target else None
        if not old or old.ip != ip:
            await _check_pools(client, sections, ip)
        values: dict[str, Any] = {"mac": " ".join(macs), "ip": ip}
        if name:
            values["name"] = name
        dns = data.get("dns")
        if dns is None and name and not old:
            dns = True  # as LuCI does: a name given to a new lease is published
        if dns is not None:
            values["dns"] = "1" if dns else "0"
        if leasetime:
            values["leasetime"] = leasetime
        lease = StaticLease(
            macs=macs,
            ip=ip,
            name=name or (old.name if old else ""),
            dns=dns if dns is not None else (old.dns if old else False),
            leasetime=leasetime or (old.leasetime if old else None),
        )

        async def change() -> None:
            if target:
                await client.uci_set(DHCP_CONFIG, target, values)
            else:
                await client.uci_add(DHCP_CONFIG, "host", values)

        # Without a difference there is nothing to commit; only a reload may be due
        if old and replace(old, macs=sorted(old.macs)) == replace(
            lease, macs=sorted(lease.macs)
        ):
            await _retry_reload(client)
        else:
            await _apply_lease_change(client, sections, change)

    if not call.return_response:
        return None
    # The change is saved: the live lease is a courtesy and never raises. It takes
    # several router calls, so it is read once the lock is free.
    try:
        return {"lease": (await _lease_items(client, {"": lease}))[0]}
    except Exception as err:
        _LOGGER.debug("Could not join the live lease to the saved one: %s", err)
        return {"lease": _describe(lease, None)}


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
    """Delete every static lease that shares a MAC address with the given ones."""
    client = _client(call)
    macs = set(_macs(call.data["mac"]))
    async with entry_lock(client):
        sections = await _begin(client)
        hosts = _hosts(sections)
        sids = _matching(hosts, list(macs))
        for mac in sorted(macs):
            if sum(mac in host.macs for host in hosts.values()) > 1:
                raise _invalid("mac_in_several_leases", mac=mac)
        if not sids:
            await _retry_reload(client)
            return

        async def change() -> None:
            for sid in sids:
                await client.uci_delete(DHCP_CONFIG, sid)

        await _apply_lease_change(client, sections, change)


def register_dhcp_services(hass: HomeAssistant) -> None:
    """Register the static lease actions, which only administrators may call."""
    entry = {vol.Required("config_entry_id"): cv.string}
    mac = vol.All(cv.ensure_list, [cv.string])  # an empty list is no_mac, in _macs
    lease = {
        vol.Required("mac"): mac,
        vol.Required("ip"): cv.string,
        vol.Optional("name"): cv.string,
        vol.Optional("dns"): cv.boolean,
        vol.Optional("leasetime"): cv.string,
    }
    # The first two actions took `entry_id`, which stays accepted next to
    # `config_entry_id`.
    legacy_entry = {
        vol.Exclusive("config_entry_id", "entry"): cv.string,
        vol.Exclusive("entry_id", "entry"): cv.string,
    }
    has_entry = cv.has_at_least_one_key("config_entry_id", "entry_id")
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
            vol.Schema({**entry, **lease}),
            SupportsResponse.OPTIONAL,
        ),
        (
            SERVICE_ADD_STATIC_LEASE,
            _handle_add,
            vol.All(vol.Schema({**legacy_entry, **lease}), has_entry),
            SupportsResponse.OPTIONAL,
        ),
        (
            SERVICE_DELETE_STATIC_LEASE,
            _handle_delete,
            vol.All(
                vol.Schema({**legacy_entry, vol.Required("mac"): mac}),
                has_entry,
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
