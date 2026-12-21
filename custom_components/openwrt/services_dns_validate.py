"""Validation helpers for OpenWrt local DNS record services."""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Mapping
from typing import Any

from homeassistant.exceptions import ServiceValidationError

from .helpers.https_rr import (
    HTTPS_RRNUMBER,
    HttpsRecord,
    decode_https,
    encode_https,
    normalize_hex,
)
from .services_dhcp import _invalid

# An underscore is allowed: HTTPS records for a port are named like _8443._https.example.com
_LABEL = re.compile(r"(?!-)[A-Za-z0-9_-]{1,63}(?<!-)")
# Printable characters but the comma: protocols are separate list items, not "h2,h3"
_ALPN_ID = re.compile(r"[\x21-\x2b\x2d-\x7e]{1,255}")
_HEX = re.compile(r"(?:[0-9a-f]{2})*")
# Input policy: dnsmasq answers these types itself (A, NS, CNAME, SOA, PTR, MX, TXT,
# AAAA and SRV), so a raw record of one is refused
_DNSMASQ_RRTYPES = frozenset({1, 2, 5, 6, 12, 15, 16, 28, 33})
# OpenWrt writes a dnsrr as one `--dns-rr=name,number,hex` line of the dnsmasq config,
# and dnsmasq reads a config line into a buffer of about 1024 bytes. A longer line is
# cut into a bogus option, and dnsmasq then refuses to start.
_MAX_LINE = 1000


def _bare(name: str) -> str:
    """The form names are compared in: lowercase, without a trailing dot."""
    return name.removesuffix(".").lower()


def _key(rtype: str, name: str, rrnumber: Any = None) -> tuple[Any, ...]:
    """What identifies a record: its type and name, and for a raw RR its number."""
    return (rtype, _bare(name), rrnumber if rtype == "RR" else None)


def _key_of(record: dict[str, Any]) -> tuple[Any, ...]:
    return _key(record["type"], record["name"], record.get("rrnumber"))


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
