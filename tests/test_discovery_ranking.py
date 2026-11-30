"""Test the ranking of routers found by automatic discovery."""

from unittest.mock import AsyncMock, patch

import pytest

# A real OpenWrt router (resolved hostname, answers on ubus, LuCI and SSH)
# found among hosts that only passed the LuCI probe, in scan order.
PROBED = {
    "192.168.1.25": ["luci_rpc"],
    "192.168.1.4": ["ubus", "luci_rpc", "ssh"],
    "192.168.1.126": ["luci_rpc"],
    "192.168.1.9": ["luci_rpc"],
}


def _router(host, capabilities, hostname=None):
    return {
        "host": host,
        "hostname": hostname or host,
        "capabilities": capabilities,
        "method": "ubus" if "ubus" in capabilities else capabilities[0],
    }


def _ranked(routers):
    from custom_components.openwrt.flows.discovery import _router_rank

    return [r["host"] for r in sorted(routers, key=_router_rank)]


def test_rank_prefers_more_capabilities_then_ubus_then_hostname() -> None:
    """Each signal outranks the ones after it."""
    assert _ranked(
        [
            _router("10.0.0.1", ["luci_rpc"], "named.lan"),
            _router("10.0.0.2", ["luci_rpc"]),
            _router("10.0.0.3", ["ubus"]),
            _router("10.0.0.4", ["luci_rpc", "ssh"]),
            _router("10.0.0.5", ["ubus", "luci_rpc"]),
            _router("10.0.0.6", ["ubus", "luci_rpc", "ssh"]),
        ]
    ) == ["10.0.0.6", "10.0.0.5", "10.0.0.4", "10.0.0.3", "10.0.0.1", "10.0.0.2"]


def test_rank_breaks_ties_by_numeric_ip() -> None:
    """Equal candidates keep the same order on every scan, by IP, not text."""
    routers = [_router(host, ["luci_rpc"]) for host in ("10.0.0.10", "10.0.0.9")]
    assert _ranked(routers) == _ranked(reversed(routers)) == ["10.0.0.9", "10.0.0.10"]


def test_rank_accepts_hostnames_as_hosts() -> None:
    """A host that is not an IP sorts after IPs instead of raising."""
    assert _ranked(
        [_router("router.lan", ["luci_rpc"]), _router("10.0.0.2", ["luci_rpc"])]
    ) == ["10.0.0.2", "router.lan"]


@pytest.mark.parametrize("scan_order", [list(PROBED), list(reversed(PROBED))])
async def test_select_device_lists_best_router_first(hass, scan_order) -> None:
    """The select step lists the likeliest router first and preselects it."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    flow = OpenWrtConfigFlow()
    flow.hass = hass

    async def probe(host):
        hostname = "router-a.lan" if host == "192.168.1.4" else None
        return _router(host, PROBED[host], hostname)

    with (
        patch.object(
            flow, "_async_get_potential_hosts", AsyncMock(return_value=scan_order)
        ),
        patch.object(flow, "_async_probe_router", side_effect=probe),
    ):
        result = await flow.async_step_user({"flow_type": "discovery"})

    assert result["step_id"] == "select_device"
    (key,) = result["data_schema"].schema
    assert key.default() == "192.168.1.4"
    assert list(result["data_schema"].schema[key].container) == [
        "192.168.1.4",
        "192.168.1.9",
        "192.168.1.25",
        "192.168.1.126",
        "manual",
    ]

    result = await flow.async_step_select_device({"device": "192.168.1.4"})
    assert result["step_id"] == "confirm_discovery"
    placeholders = result["description_placeholders"]
    assert placeholders
    assert placeholders["host"] == "192.168.1.4"
