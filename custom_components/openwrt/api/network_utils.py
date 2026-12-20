"""Network API parsing helpers."""

from __future__ import annotations

from typing import Any


def format_ipv6_prefixes(prefixes: Any) -> list[str]:
    """Format OpenWrt IPv6 prefix records as CIDR strings."""
    if not isinstance(prefixes, list):
        return []

    formatted: list[str] = []
    for prefix in prefixes:
        value = _format_ipv6_cidr(prefix)
        if value:
            formatted.append(value)

    return formatted


def get_ipv6_assigned_address(assignments: Any) -> str:
    """Return the first interface-local address from IPv6 prefix assignments."""
    if not isinstance(assignments, list):
        return ""

    for assignment in assignments:
        if not isinstance(assignment, dict):
            continue
        local_address = assignment.get("local-address")
        if not isinstance(local_address, dict):
            continue
        address = local_address.get("address")
        if address is not None and str(address).strip():
            return str(address).strip()

    return ""


def format_ipv6_prefix_assignments(assignments: Any) -> list[dict[str, Any]]:
    """Format assigned prefixes and their local addresses for sensor attributes."""
    if not isinstance(assignments, list):
        return []

    formatted: list[dict[str, Any]] = []
    for assignment in assignments:
        if not isinstance(assignment, dict):
            continue

        prefix = _format_ipv6_cidr(assignment)
        local_address = _format_ipv6_cidr(assignment.get("local-address"))
        item: dict[str, Any] = {}
        if prefix:
            item["prefix"] = prefix
        if local_address:
            item["local_address"] = local_address
        for lifetime in ("preferred", "valid"):
            if assignment.get(lifetime) is not None:
                item[lifetime] = assignment[lifetime]
        if item:
            formatted.append(item)

    return formatted


def _format_ipv6_cidr(value: Any) -> str:
    """Format an OpenWrt address/mask object as a CIDR string."""
    if not isinstance(value, dict):
        return ""

    address = value.get("address")
    if address is None or not str(address).strip():
        return ""

    mask = value.get("mask")
    if mask is not None and str(mask).strip():
        return f"{address}/{mask}"
    return str(address)
