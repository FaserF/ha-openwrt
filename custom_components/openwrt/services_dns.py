"""Local DNS record actions: the dnsmasq `domain`, `cname` and `dnsrr` sections of /etc/config/dhcp."""

from __future__ import annotations

import ipaddress
import logging
import re
from collections.abc import Mapping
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
from .services_dhcp import DHCP_CONFIG, _apply, _client, _invalid, _read, entry_lock

_LOGGER = logging.getLogger(__name__)

# An underscore is allowed: HTTPS records for a port are named like _8443._https.example.com
_LABEL = re.compile(r"(?!-)[A-Za-z0-9_-]{1,63}(?<!-)")
_ALPN_ID = re.compile(r"[\x21-\x7e]{1,255}")
_HEX = re.compile(r"(?:[0-9a-f]{2})+")
_TYPES = ("A", "AAAA", "CNAME", "HTTPS", "RR")
# UCI section type, and the option that holds the name
_SECTION = {
    "A": ("domain", "name"),
    "AAAA": ("domain", "name"),
    "CNAME": ("cname", "cname"),
    "HTTPS": ("dnsrr", "rrname"),
    "RR": ("dnsrr", "rrname"),
}
# dnsmasq answers these itself, and it does not start with a --dns-rr for one of them:
# NS, CNAME, SOA, PTR, MX, TXT, AAAA, SRV and A
_DNSMASQ_RRTYPES = frozenset({1, 2, 5, 6, 12, 15, 16, 28, 33})

_LIST = vol.All(cv.ensure_list, [cv.string])
_INT = vol.Coerce(int)
_RECORD_KEY = {
    vol.Required("config_entry_id"): cv.string,
    vol.Required("type"): vol.All(cv.string, vol.Upper, vol.In(_TYPES)),
    vol.Required("name"): cv.string,
    vol.Optional("rrnumber"): _INT,
}
_SET_FIELDS = {
    **_RECORD_KEY,
    vol.Optional("address"): cv.string,
    vol.Optional("target"): cv.string,
    vol.Optional("priority"): _INT,
    vol.Optional("alpn"): _LIST,
    vol.Optional("port"): _INT,
    vol.Optional("ipv4hint"): _LIST,
    vol.Optional("ipv6hint"): _LIST,
    vol.Optional("hexdata"): cv.string,
}


def _bare(name: str) -> str:
    """The form names are compared in: lowercase, without a trailing dot."""
    return name.removesuffix(".").lower()


def _key(rtype: str, name: str, rrnumber: int | None = None) -> tuple[Any, ...]:
    """What identifies a record: its type and name, and for a raw RR its number."""
    return (rtype, _bare(name), rrnumber if rtype == "RR" else None)


def _key_of(record: dict[str, Any]) -> tuple[Any, ...]:
    return _key(record["type"], record["name"], record.get("rrnumber"))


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


def _rr_record(
    source: str, name: str, number: Any, hexdata: str
) -> dict[str, Any] | None:
    """Describe a dnsrr: an HTTPS record when its data decodes, else a raw RR."""
    try:
        rrnumber = int(number)
    except (TypeError, ValueError):
        _LOGGER.debug("Skipping DNS record %s: %r is not a record type", name, number)
        return None
    options = {"source": source, "editable": source == "section"}
    https = decode_https(hexdata) if rrnumber == HTTPS_RRNUMBER else None
    if https:
        return _record("HTTPS", name, **options, **asdict(https))
    return _record("RR", name, **options, rrnumber=rrnumber, hexdata=hexdata)


def _domain_record(values: dict[str, Any]) -> dict[str, Any]:
    """A `domain` section is one name and address; several names make it read-only."""
    names = values.get("name") or []
    names = names.split() if isinstance(names, str) else names
    address = values.get("ip")
    try:
        version = ipaddress.ip_address(address).version
    except ValueError:
        version = 0  # not an address: listed as stored, but not editable
    return _record(
        "AAAA" if version == 6 else "A",
        " ".join(names),
        editable=len(names) == 1 and version != 0,
        address=str(address or ""),
    )


def _records(sections: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Describe every DNS record of the dhcp config, in the order of the file.

    Each record comes with the id of its section. That id changes whenever a section
    before it is added or deleted, so use it only within the read that returned it.
    """
    found: list[tuple[str, dict[str, Any] | None]] = []
    for sid, values in sorted(
        sections.items(), key=lambda item: item[1].get(".index", 0)
    ):
        kind = values.get(".type")
        if kind == "domain":
            found.append((sid, _domain_record(values)))
        elif kind == "cname":
            found.append(
                (
                    sid,
                    _record(
                        "CNAME",
                        values.get("cname", ""),
                        target=values.get("target", ""),
                    ),
                )
            )
        elif kind == "dnsrr":
            found.append(
                (
                    sid,
                    _rr_record(
                        "section",
                        values.get("rrname", ""),
                        values.get("rrnumber"),
                        values.get("hexdata", ""),
                    ),
                )
            )
        elif kind == "dnsmasq":
            entries = values.get("dns_rr") or []
            for entry in [entries] if isinstance(entries, str) else entries:
                name, _, rest = entry.partition(",")
                number, _, hexdata = rest.partition(",")
                found.append(
                    (
                        sid,
                        _rr_record(
                            "list_option", name.strip(), number.strip(), hexdata.strip()
                        ),
                    )
                )
    return [(sid, record) for sid, record in found if record]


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


def _range(field: str, value: int, low: int, high: int) -> int:
    if not low <= value <= high:
        raise _invalid("out_of_range", field=field, min=str(low), max=str(high))
    return value


def _require(data: Mapping[str, Any], field: str) -> Any:
    if data.get(field) in (None, ""):
        raise _invalid("missing_field", field=field, type=data["type"])
    return data[field]


def _options(data: Mapping[str, Any]) -> dict[str, str]:
    """Validate the fields of the record's type and return its UCI options but the name."""
    rtype = data["type"]
    if rtype in ("A", "AAAA"):
        return {"ip": _ip(_require(data, "address"), 4 if rtype == "A" else 6)}
    if rtype == "CNAME":
        return {"target": _dns_name(_require(data, "target"))}
    if rtype == "HTTPS":
        alpn = data.get("alpn", [])
        alpn = [token.strip() for token in alpn]
        for token in alpn:
            if not _ALPN_ID.fullmatch(token):
                raise _invalid("invalid_alpn", alpn=token)
        record = HttpsRecord(
            priority=_range("priority", data.get("priority", 1), 0, 65535),
            target=_dns_name(data.get("target") or ".", root=True),
            alpn=alpn,
            port=_range("port", data["port"], 1, 65535) if "port" in data else None,
            ipv4hint=[_ip(address, 4) for address in data.get("ipv4hint", [])],
            ipv6hint=[_ip(address, 6) for address in data.get("ipv6hint", [])],
        )
        return {"rrnumber": str(HTTPS_RRNUMBER), "hexdata": encode_https(record)}
    number = _range("rrnumber", _require(data, "rrnumber"), 1, 65535)
    if number in _DNSMASQ_RRTYPES:
        raise _invalid("reserved_rrnumber", rrnumber=str(number))
    hexdata = normalize_hex(_require(data, "hexdata"))
    if not _HEX.fullmatch(hexdata):
        raise _invalid("invalid_hexdata")
    return {"rrnumber": str(number), "hexdata": hexdata}


def _check_cname(
    rtype: str,
    name: str,
    options: dict[str, str],
    records: list[dict[str, Any]],
    existing: dict[str, Any] | None,
) -> None:
    """Refuse what stops dnsmasq from starting: a name that is a CNAME and an address, or a loop."""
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


# ---- actions -------------------------------------------------------------------


async def _handle_list(call: ServiceCall) -> ServiceResponse:
    """Return the local DNS records of the router."""
    records: list[Any] = [r for _, r in _records(await _read(_client(call)))]
    return {"records": records}


async def _handle_set(call: ServiceCall) -> ServiceResponse:
    """Create a DNS record, or update the first one with this type and name."""
    data = call.data
    client = _client(call)
    rtype, name = data["type"], _dns_name(data["name"])
    options = _options(data)
    key = _key(rtype, name, data.get("rrnumber"))
    section, name_option = _SECTION[rtype]

    async with entry_lock(client):
        records = _records(await _read(client))
        sid, existing = next(
            ((s, r) for s, r in records if _key_of(r) == key), (None, None)
        )
        if existing and not existing["editable"]:
            raise _invalid("dns_record_not_editable", name=existing["name"])
        _check_cname(rtype, name, options, [r for _, r in records], existing)

        # an update keeps the form the name is stored in (case, trailing dot)
        values = {name_option: existing["name"] if existing else name, **options}
        record = _records({"new": {".type": section, **values}})[0][1]

        async def change() -> None:
            if sid:
                await client.uci_set(DHCP_CONFIG, sid, values)
            else:
                await client.uci_add(DHCP_CONFIG, section, values)

        # Without a difference there is nothing to commit, and no reason to reload
        if record != existing:
            await _apply(client, change)

    if not call.return_response:
        return None
    # The read-back is a courtesy: the change is saved, so it never raises.
    try:
        records = _records(await _read(client))
        record = next((r for _, r in records if _key_of(r) == key), record)
    except Exception as err:
        _LOGGER.debug("Could not read back the saved DNS record: %s", err)
    return {"record": record}


async def _handle_delete(call: ServiceCall) -> None:
    """Delete every DNS record with this type and name."""
    data = call.data
    client = _client(call)
    rtype, name = data["type"], data["name"].strip()
    if rtype == "RR":
        _require(data, "rrnumber")
    key = _key(rtype, name, data.get("rrnumber"))
    async with entry_lock(client):
        matches = [
            (s, r) for s, r in _records(await _read(client)) if _key_of(r) == key
        ]
        if not matches:
            return  # no such record, nothing to do
        sids = [s for s, r in matches if r["editable"]]
        if not sids:
            raise _invalid("dns_record_not_editable", name=name)

        async def change() -> None:
            for sid in sids:
                await client.uci_delete(DHCP_CONFIG, sid)

        await _apply(client, change)


def register_dns_services(hass: HomeAssistant) -> None:
    """Register the DNS record actions, which only administrators may call."""
    entry = {vol.Required("config_entry_id"): cv.string}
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
            vol.Schema(_SET_FIELDS),
            SupportsResponse.OPTIONAL,
        ),
        (
            SERVICE_DELETE_DNS_RECORD,
            _handle_delete,
            vol.Schema(_RECORD_KEY),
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
