"""Local DNS record actions: the name overrides of the dnsmasq config in /etc/config/dhcp.

Editable are the `domain` (A, AAAA), `cname` and `dnsrr` (HTTPS, raw RR) sections.
The `hostrecord` sections and the `address` list option of the dnsmasq section are
listed read-only, so that they count in the checks.

A record is identified by its type and name (and its number, for a raw RR), never by
its UCI section id: the id of an anonymous section is rebuilt from its position
whenever the file is parsed, so it moves as soon as an earlier section is added or
removed.
"""

from __future__ import annotations

import ipaddress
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
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_admin_service

from .api.base import OpenWrtClient
from .const import (
    DOMAIN,
    SERVICE_DELETE_DNS_RECORD,
    SERVICE_LIST_DNS_RECORDS,
    SERVICE_SET_DNS_RECORD,
)
from .helpers.https_rr import HTTPS_RRNUMBER, normalize_hex
from .services_dhcp import (
    DHCP_CONFIG,
    _apply,
    _begin,
    _client,
    _invalid,
    _read,
    _retry_reload,
    entry_lock,
)
from .services_dns_validate import _ALPN_ID as _ALPN_ID
from .services_dns_validate import _DNSMASQ_RRTYPES as _DNSMASQ_RRTYPES
from .services_dns_validate import _HEX as _HEX
from .services_dns_validate import _LABEL as _LABEL
from .services_dns_validate import _MAX_LINE as _MAX_LINE
from .services_dns_validate import _alpn as _alpn
from .services_dns_validate import _bare as _bare
from .services_dns_validate import _check_cname as _check_cname
from .services_dns_validate import _check_https as _check_https
from .services_dns_validate import _dns_name as _dns_name
from .services_dns_validate import _https_data as _https_data
from .services_dns_validate import _ip as _ip
from .services_dns_validate import _key as _key
from .services_dns_validate import _key_of as _key_of
from .services_dns_validate import _options as _options
from .services_dns_validate import _range as _range
from .services_dns_validate import _require as _require

_TYPES = ("A", "AAAA", "CNAME", "HTTPS", "RR")
# UCI section type, and the option that holds the name
_SECTION = {
    "A": ("domain", "name"),
    "AAAA": ("domain", "name"),
    "CNAME": ("cname", "cname"),
    "HTTPS": ("dnsrr", "rrname"),
    "RR": ("dnsrr", "rrname"),
}
_INT = vol.Coerce(int)


# ---- listing -------------------------------------------------------------------


def _record(
    rtype: str,
    name: str,
    *,
    source: str = "section",
    editable: bool = True,
    **fields: Any,
) -> dict[str, Any]:
    return {
        "source": source,
        "editable": editable,
        "type": rtype,
        "name": name,
        **fields,
    }


def _words(value: Any) -> list[str]:
    """The words of an option that the init script reads with `for word in $option`."""
    items = [value] if isinstance(value, str) else (value or [])
    return [word for item in items for word in str(item).split()]


def _address_records(
    names: list[str],
    addresses: list[str],
    *,
    source: str = "section",
    editable: bool = True,
) -> list[dict[str, Any]]:
    """One A or AAAA record per name and address; only a single pair is editable."""
    editable = editable and len(names) == 1 and len(addresses) == 1
    records = []
    for name in names:
        for address in addresses:
            try:
                version = ipaddress.ip_address(address).version
            except ValueError:
                version = 0  # not an address: listed as stored, but never editable
            records.append(
                _record(
                    "AAAA" if version == 6 else "A",
                    name,
                    source=source,
                    editable=editable and version != 0,
                    address=address,
                )
            )
    return records


def _rr_record(source: str, name: str, number: Any, hexdata: str) -> dict[str, Any]:
    """Describe a dnsrr: an HTTPS record when its data can be edited as one, else a raw RR."""
    editable = source == "section"
    hexdata = normalize_hex(hexdata)
    try:
        rrnumber = int(number)
    except (TypeError, ValueError):
        # the init script ignores it: show what is stored, read-only
        return _record(
            "RR",
            name,
            source=source,
            editable=False,
            rrnumber=str(number or ""),
            hexdata=hexdata,
        )
    https = _https_data(hexdata) if rrnumber == HTTPS_RRNUMBER else None
    if https:
        return _record("HTTPS", name, source=source, editable=editable, **asdict(https))
    return _record(
        "RR",
        name,
        source=source,
        editable=editable and 1 <= rrnumber <= 65535,
        rrnumber=rrnumber,
        hexdata=hexdata,
    )


def _describe(rtype: str, name: str, options: dict[str, str]) -> dict[str, Any]:
    """The record that these options make, as list_dns_records would show it."""
    if rtype in ("A", "AAAA"):
        return _record(rtype, name, address=options["ip"])
    if rtype == "CNAME":
        return _record(rtype, name, target=options["target"])
    return _rr_record("section", name, options["rrnumber"], options["hexdata"])


def _list_options(values: dict[str, Any]) -> list[dict[str, Any]]:
    """The read-only records of the `address` list of the dnsmasq section."""
    records: list[dict[str, Any]] = []
    address = values.get("address") or []
    for entry in [address] if isinstance(address, str) else address:
        # --address=/name/name/address, which also answers for the subdomains
        *names, ip = entry.strip().strip("/").split("/")
        records += _address_records(
            [name for name in names if name], [ip], source="list_option", editable=False
        )
    return records


def _records(sections: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Describe every DNS record of the dhcp config, in the order of the file.

    Each record comes with the id of its section. That id changes whenever a section
    before it is added or deleted, so use it only within the read that returned it.
    """
    found: list[tuple[str, dict[str, Any]]] = []
    for sid, values in sorted(
        sections.items(), key=lambda item: item[1].get(".index", 0)
    ):
        kind = values.get(".type")
        if kind == "domain":
            records = _address_records(
                _words(values.get("name")), _words(values.get("ip"))
            )
        elif kind == "hostrecord":
            records = _address_records(
                _words(values.get("name")), _words(values.get("ip")), editable=False
            )
        elif kind == "cname":
            records = [
                _record(
                    "CNAME", values.get("cname", ""), target=values.get("target", "")
                )
            ]
        elif kind == "dnsrr":
            records = [
                _rr_record(
                    "section",
                    values.get("rrname", ""),
                    values.get("rrnumber"),
                    values.get("hexdata", ""),
                )
            ]
        elif kind == "dnsmasq":
            records = _list_options(values)
        else:
            continue
        found += [(sid, record) for record in records]
    return found


# ---- actions -------------------------------------------------------------------


async def _save(client: OpenWrtClient, change: Callable[[], Awaitable[None]]) -> None:
    """Commit a change, then reload dnsmasq: it serves DNS even when odhcpd serves DHCP."""
    await _apply(client, change, ("dnsmasq",))


async def _handle_list(call: ServiceCall) -> ServiceResponse:
    """Return the local DNS records of the router."""
    records: list[Any] = [r for _, r in _records(await _read(_client(call)))]
    return {"records": records}


async def _handle_set(call: ServiceCall) -> ServiceResponse:
    """Create a DNS record, or update the first one with this type and name."""
    data = call.data
    client = _client(call)
    rtype, name = data["type"], _dns_name(data["name"])
    options = _options(data, name)
    key = _key(rtype, name, data.get("rrnumber"))
    section, name_option = _SECTION[rtype]

    async with entry_lock(client):
        sections = await _begin(client)
        records = _records(sections)
        matches = [(s, r) for s, r in records if _key_of(r) == key]
        if any(not r["editable"] for _, r in matches):
            raise _invalid("dns_record_not_editable", name=name)
        sid, existing = matches[0] if matches else (None, None)
        _check_cname(rtype, name, options, [r for _, r in records], existing)

        # an update keeps the form the name is stored in (case, trailing dot)
        name = existing["name"] if existing else name
        values = {name_option: name, **options}
        record = _describe(rtype, name, options)

        async def change() -> None:
            if sid:
                await client.uci_set(DHCP_CONFIG, sid, values)
            else:  # an empty value is no option at all
                await client.uci_add(
                    DHCP_CONFIG, section, {k: v for k, v in values.items() if v}
                )

        # Without a difference there is nothing to commit; only a reload may be due
        if record == existing:
            await _retry_reload(client)
        else:
            await _save(client, change)

    return {"record": record} if call.return_response else None


async def _handle_delete(call: ServiceCall) -> None:
    """Delete every DNS record with this type and name."""
    data = call.data
    client = _client(call)
    rtype, name = data["type"], data["name"].strip()
    if rtype == "RR":
        _require(data, "rrnumber")
    key = _key(rtype, name, data.get("rrnumber"))
    async with entry_lock(client):
        sections = await _begin(client)
        matches = [(s, r) for s, r in _records(sections) if _key_of(r) == key]
        if not matches:
            await _retry_reload(client)  # no such record, nothing to delete
            return
        if any(not r["editable"] for _, r in matches):
            raise _invalid("dns_record_not_editable", name=name)

        async def change() -> None:
            for sid, _ in matches:
                await client.uci_delete(DHCP_CONFIG, sid)

        await _save(client, change)


def register_dns_services(hass: HomeAssistant) -> None:
    """Register the DNS record actions, which only administrators may call."""
    entry = {vol.Required("config_entry_id"): cv.string}
    list_of = vol.All(cv.ensure_list, [cv.string])
    record_key = {
        **entry,
        vol.Required("type"): vol.All(vol.Upper, vol.In(_TYPES)),
        vol.Required("name"): cv.string,
        vol.Optional("rrnumber"): _INT,
    }
    record = {
        **record_key,
        vol.Optional("address"): cv.string,
        vol.Optional("target"): cv.string,
        vol.Optional("priority"): _INT,
        vol.Optional("alpn"): list_of,
        vol.Optional("port"): vol.Maybe(_INT),
        vol.Optional("ipv4hint"): list_of,
        vol.Optional("ipv6hint"): list_of,
        vol.Optional("hexdata"): cv.string,
        # a record as list_dns_records returns it can be fed back: these two are ignored
        vol.Optional("source"): cv.string,
        vol.Optional("editable"): cv.boolean,
    }
    actions: tuple[tuple[str, Any, Any, SupportsResponse], ...] = (
        (
            SERVICE_LIST_DNS_RECORDS,
            _handle_list,
            vol.Schema(entry),
            SupportsResponse.ONLY,
        ),
        (
            SERVICE_SET_DNS_RECORD,
            _handle_set,
            vol.Schema(record),
            SupportsResponse.OPTIONAL,
        ),
        (
            SERVICE_DELETE_DNS_RECORD,
            _handle_delete,
            vol.Schema(record_key),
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
