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
import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import asdict
from typing import Any

import voluptuous as vol
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_admin_service

from .api.base import OpenWrtClient
from .const import (
    DOMAIN,
    SERVICE_DELETE_DNS_RECORD,
    SERVICE_LIST_DNS_RECORDS,
    SERVICE_SET_DNS_RECORD,
)
from .helpers.https_rr import (
    HTTPS_RRNUMBER,
    HttpsRecord,
    decode_https,
    encode_https,
    normalize_hex,
)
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

# An underscore is allowed: HTTPS records for a port are named like _8443._https.example.com
_LABEL = re.compile(r"(?!-)[A-Za-z0-9_-]{1,63}(?<!-)")
# Printable characters but the comma: protocols are separate list items, not "h2,h3"
_ALPN_ID = re.compile(r"[\x21-\x2b\x2d-\x7e]{1,255}")
_HEX = re.compile(r"(?:[0-9a-f]{2})*")
_TYPES = ("A", "AAAA", "CNAME", "HTTPS", "RR")
# UCI section type, and the option that holds the name
_SECTION = {
    "A": ("domain", "name"),
    "AAAA": ("domain", "name"),
    "CNAME": ("cname", "cname"),
    "HTTPS": ("dnsrr", "rrname"),
    "RR": ("dnsrr", "rrname"),
}
# Input policy: dnsmasq answers these types itself (A, NS, CNAME, SOA, PTR, MX, TXT,
# AAAA and SRV), so a raw record of one is refused
_DNSMASQ_RRTYPES = frozenset({1, 2, 5, 6, 12, 15, 16, 28, 33})
# OpenWrt writes a dnsrr as one `--dns-rr=name,number,hex` line of the dnsmasq config,
# and dnsmasq reads a config line into a buffer of about 1024 bytes. A longer line is
# cut into a bogus option, and dnsmasq then refuses to start.
_MAX_LINE = 1000

_INT = vol.Coerce(int)


def _bare(name: str) -> str:
    """The form names are compared in: lowercase, without a trailing dot."""
    return name.removesuffix(".").lower()


def _key(rtype: str, name: str, rrnumber: Any = None) -> tuple[Any, ...]:
    """What identifies a record: its type and name, and for a raw RR its number."""
    return (rtype, _bare(name), rrnumber if rtype == "RR" else None)


def _key_of(record: dict[str, Any]) -> tuple[Any, ...]:
    return _key(record["type"], record["name"], record.get("rrnumber"))


# ---- validation ----------------------------------------------------------------


def _dns_name(name: str, *, root: bool = False) -> str:
    """Strip and check dot separated labels of 1..63 characters, 253 in all."""
    name = name.strip()
    host = name.removesuffix(".")
    if (root and name == ".") or (
        0 < len(host) <= 253 and all(_LABEL.fullmatch(x) for x in host.split("."))
    ):
        return name
    raise _invalid("invalid_dns_name", name=name)


def _ip(value: str, version: int) -> str:
    value = value.strip()
    try:
        valid = ipaddress.ip_address(value).version == version and "%" not in value
    except ValueError:
        valid = False
    if not valid:
        raise _invalid("invalid_dns_address", address=value, family=f"IPv{version}")
    return value


def _alpn(token: str) -> str:
    token = token.strip()
    if not _ALPN_ID.fullmatch(token):
        raise _invalid("invalid_alpn", alpn=token)
    return token


def _range(field: str, value: int, low: int, high: int) -> int:
    if not low <= value <= high:
        raise _invalid("out_of_range", field=field, min=str(low), max=str(high))
    return value


def _require(data: Mapping[str, Any], field: str) -> Any:
    if data.get(field) in (None, ""):
        raise _invalid("missing_field", field=field, type=data["type"])
    return data[field]


def _check_https(record: HttpsRecord) -> HttpsRecord:
    """Validate the fields of an HTTPS record and return them stripped.

    Priority 0 is alias mode (RFC 9460 section 2.4.2): it needs a real target, and
    clients ignore any parameter. A dot as the target only makes sense above 0.
    """
    checked = HttpsRecord(
        priority=_range("priority", record.priority, 0, 65535),
        target=_dns_name(record.target, root=True),
        alpn=[_alpn(token) for token in record.alpn],
        port=None if record.port is None else _range("port", record.port, 1, 65535),
        ipv4hint=[_ip(address, 4) for address in record.ipv4hint],
        ipv6hint=[_ip(address, 6) for address in record.ipv6hint],
    )
    if checked.priority == 0:
        if checked.target == ".":
            raise _invalid("alias_needs_target")
        if (
            checked.alpn
            or checked.port is not None
            or checked.ipv4hint
            or checked.ipv6hint
        ):
            raise _invalid("alias_has_parameters")
    return checked


def _https_data(hexdata: str) -> HttpsRecord | None:
    """The HTTPS record that these data are, if it can be edited as fields."""
    record = decode_https(hexdata)
    try:
        return _check_https(record) if record else None
    except ServiceValidationError:
        return None


def _options(data: Mapping[str, Any], name: str) -> dict[str, str]:
    """Validate the fields of the record's type and return its UCI options but the name."""
    rtype = data["type"]
    if rtype in ("A", "AAAA"):
        return {"ip": _ip(_require(data, "address"), 4 if rtype == "A" else 6)}
    if rtype == "CNAME":
        return {"target": _dns_name(_require(data, "target"))}
    if rtype == "HTTPS":
        number = HTTPS_RRNUMBER
        record = _check_https(
            HttpsRecord(
                priority=data.get("priority", 1),
                target=data.get("target") or ".",
                alpn=data.get("alpn") or [],
                port=data.get("port"),
                ipv4hint=data.get("ipv4hint") or [],
                ipv6hint=data.get("ipv6hint") or [],
            )
        )
        try:
            hexdata = encode_https(record)
        except ValueError as err:  # the fields are valid, so a value is too large
            raise _invalid("record_too_long", max=str(_MAX_LINE)) from err
    else:
        number = _range("rrnumber", _require(data, "rrnumber"), 1, 65535)
        if number in _DNSMASQ_RRTYPES:
            raise _invalid("reserved_rrnumber", rrnumber=str(number))
        hexdata = normalize_hex(data.get("hexdata") or "")  # dnsmasq takes none too
        if not _HEX.fullmatch(hexdata):
            raise _invalid("invalid_hexdata")
        if number == HTTPS_RRNUMBER and _https_data(hexdata):
            raise _invalid("rr_is_https")  # it would be listed, and matched, as HTTPS
    if (
        len(f"--dns-rr={name},{number}" + (f",{hexdata}" if hexdata else ""))
        > _MAX_LINE
    ):
        raise _invalid("record_too_long", max=str(_MAX_LINE))
    return {"rrnumber": str(number), "hexdata": hexdata}


def _check_cname(
    rtype: str,
    name: str,
    options: dict[str, str],
    records: list[dict[str, Any]],
    existing: dict[str, Any] | None,
) -> None:
    """Input policy: a name is not both a CNAME and an address, and a CNAME has no loop."""
    if rtype not in ("A", "AAAA", "CNAME"):
        return
    bare = _bare(name)
    clashing = {"A", "AAAA"} if rtype == "CNAME" else {"CNAME"}
    if any(r["type"] in clashing and _bare(r["name"]) == bare for r in records):
        raise _invalid("cname_conflict", name=name)
    if rtype != "CNAME":
        return
    targets = {
        _bare(r["name"]): _bare(r["target"])
        for r in records
        if r["type"] == "CNAME" and r is not existing
    }
    hop, seen = _bare(options["target"]), set[str]()
    while hop and hop not in seen:
        if hop == bare:
            raise _invalid("cname_loop", name=name, target=options["target"])
        seen.add(hop)
        hop = targets.get(hop, "")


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
