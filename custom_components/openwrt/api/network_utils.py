"""Network API parsing helpers."""

from __future__ import annotations

from typing import Any


def format_ipv6_prefixes(prefixes: Any) -> list[str]:
    """Format OpenWrt IPv6 prefix records as CIDR strings."""
    if not isinstance(prefixes, list):
        return []

    formatted: list[str] = []
    for prefix in prefixes:
        if not isinstance(prefix, dict):
            continue

        address = prefix.get("address")
        if address is None or not str(address).strip():
            continue

        mask = prefix.get("mask")
        value = str(address)
        if mask is not None and str(mask).strip():
            value = f"{value}/{mask}"
        formatted.append(value)

    return formatted
