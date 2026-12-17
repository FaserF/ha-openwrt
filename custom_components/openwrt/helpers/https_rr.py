"""Encode and decode DNS HTTPS records (type 65, RFC 9460) to and from the hex wire format.

dnsmasq takes such a record as `--dns-rr=<name>,65,<hexdata>`. Only the SvcParams
alpn (1), port (3), ipv4hint (4) and ipv6hint (6) are understood.
"""

from __future__ import annotations

import ipaddress
import re
import struct
from dataclasses import dataclass, field

HTTPS_RRNUMBER = 65
_ALPN, _PORT, _IPV4HINT, _IPV6HINT = 1, 3, 4, 6


@dataclass
class HttpsRecord:
    """The data of an HTTPS record; a target of "." means the owner name itself."""

    priority: int = 1
    target: str = "."
    alpn: list[str] = field(default_factory=list)
    port: int | None = None
    ipv4hint: list[str] = field(default_factory=list)
    ipv6hint: list[str] = field(default_factory=list)


def normalize_hex(value: str) -> str:
    """Lowercase hex digits without the colons or spaces dnsmasq tolerates."""
    return re.sub(r"[:\s]", "", value).lower()


def _prefixed(text: str) -> bytes:
    """A length-prefixed ASCII string, as DNS labels and ALPN IDs are written."""
    return bytes([len(text)]) + text.encode("ascii")


def _param(key: int, value: bytes) -> bytes:
    return struct.pack(">HH", key, len(value)) + value


def encode_https(record: HttpsRecord) -> str:
    """Return the hex wire format, raising ValueError or struct.error on bad values."""
    labels = [label for label in record.target.split(".") if label]
    out = struct.pack(">H", record.priority)
    out += b"".join(_prefixed(label) for label in labels) + b"\0"
    if record.alpn:
        out += _param(_ALPN, b"".join(_prefixed(alpn) for alpn in record.alpn))
    if record.port is not None:
        out += _param(_PORT, struct.pack(">H", record.port))
    if record.ipv4hint:
        packed = (ipaddress.IPv4Address(a).packed for a in record.ipv4hint)
        out += _param(_IPV4HINT, b"".join(packed))
    if record.ipv6hint:
        packed = (ipaddress.IPv6Address(a).packed for a in record.ipv6hint)
        out += _param(_IPV6HINT, b"".join(packed))
    return out.hex()


def _parse(data: bytes) -> HttpsRecord:
    (priority,) = struct.unpack_from(">H", data)
    labels, i = [], 2
    while data[i]:
        labels.append(data[i + 1 : i + 1 + data[i]].decode("ascii"))
        i += 1 + data[i]
    record = HttpsRecord(priority, ".".join(labels) or ".")
    i += 1
    while i < len(data):
        key, length = struct.unpack_from(">HH", data, i)
        value = data[i + 4 : i + 4 + length]
        i += 4 + length
        if key == _ALPN:
            j = 0
            while j < len(value):
                record.alpn.append(value[j + 1 : j + 1 + value[j]].decode("ascii"))
                j += 1 + value[j]
        elif key == _PORT:
            (record.port,) = struct.unpack(">H", value)
        elif key == _IPV4HINT:
            record.ipv4hint = [
                str(ipaddress.IPv4Address(value[x : x + 4]))
                for x in range(0, len(value), 4)
            ]
        elif key == _IPV6HINT:
            record.ipv6hint = [
                str(ipaddress.IPv6Address(value[x : x + 16]))
                for x in range(0, len(value), 16)
            ]
        # any other key is skipped here and makes the round trip below fail
    return record


def decode_https(hexdata: str) -> HttpsRecord | None:
    """Decode hex data, or return None unless it encodes back to the same bytes.

    That check keeps anything this module cannot represent (other SvcParams, name
    compression, unordered or repeated keys, trailing bytes) out of an HTTPS record.
    """
    normal = normalize_hex(hexdata)
    try:
        record = _parse(bytes.fromhex(normal))
        return record if encode_https(record) == normal else None
    except (ValueError, IndexError, struct.error):
        return None
