"""Tests for matching wireless interfaces to UCI sections over ubus."""

from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from custom_components.openwrt.api.base import WirelessInterface
from custom_components.openwrt.api.ubus import UbusClient, UbusError


@pytest.fixture
def ubus_client() -> UbusClient:
    """Return a ubus client on a router with the wireless package."""
    client = UbusClient(
        MagicMock(), MagicMock(), host="192.168.1.1", username="root", password="x"
    )
    client.packages.wireless = True
    return client


def _section(device: str, ssid: str, **options: str) -> dict[str, str]:
    """Return a wifi-iface section of `uci get wireless`."""
    return {".type": "wifi-iface", "device": device, "ssid": ssid, **options}


def _iface(section: str, ssid: str, ifname: str) -> dict[str, Any]:
    """Return an interface of `network.wireless status`."""
    return {"section": section, "ifname": ifname, "config": {"ssid": ssid}}


def _router(
    uci: dict[str, Any],
    status: dict[str, Any],
    bsses: dict[str, dict[str, Any]],
    rejected: bool = False,
):
    """Simulate a router's ubus replies; `rejected` is OpenWrt 25.12 over HTTP."""

    async def call(obj: str, method: str, params: dict[str, Any] | None = None):
        if obj == "network.wireless" and method == "status":
            if rejected:
                raise UbusError("Ubus call failed with code 2")
            return status
        if obj == "luci-rpc" and method == "getWirelessDevices":
            return status
        if obj == "uci" and method == "get":
            return {"values": uci}
        if obj == "iwinfo" and method == "devices":
            return {"devices": list(bsses)}
        if obj == "iwinfo" and method == "info":
            return bsses.get((params or {}).get("device", ""), {})
        if obj.startswith("hostapd.") and method == "get_status":
            return bsses.get(obj.removeprefix("hostapd."), {})
        return {}

    return call


@pytest.mark.asyncio
@pytest.mark.parametrize("rejected", [False, True])
async def test_disabled_section_does_not_take_over_wifinet_section(
    ubus_client: UbusClient, rejected: bool
) -> None:
    """A disabled section at position N must leave section wifinetN alone."""
    uci = {
        "radio0": {".type": "wifi-device", "band": "2g"},
        "default_radio0": _section("radio0", "Main"),
        "wifinet2": _section("radio0", "Guest"),
        # Third wifi-iface section, so its positional alias is "wifinet2".
        "temp_radio0": _section("radio0", "Temp", disabled="1"),
    }
    status = {
        "radio0": {
            "interfaces": [
                _iface("default_radio0", "Main", "phy0-ap0"),
                _iface("wifinet2", "Guest", "phy0-ap1"),
            ]
        }
    }

    router = _router(uci, status, {}, rejected)
    with patch.object(ubus_client, "_call", side_effect=router):
        interfaces = await ubus_client.get_wireless_interfaces()

    assert {w.section: (w.ssid, w.ifname, w.interface_enabled) for w in interfaces} == {
        "default_radio0": ("Main", "phy0-ap0", True),
        "wifinet2": ("Guest", "phy0-ap1", True),
        "temp_radio0": ("Temp", "", False),
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("pending", "unlisted_before", "added"),
    [
        (True, [], []),  # only leftovers of UCI networks
        (False, [], ["phy1-ap3", "phy1-ap2"]),  # settled netifd: both are new
        (True, ["phy1-ap3"], ["phy1-ap3"]),  # never listed, kept during a reload
    ],
)
@pytest.mark.parametrize("rejected", [False, True])
async def test_leftover_bss_is_not_added_while_netifd_reconfigures(
    ubus_client: UbusClient,
    rejected: bool,
    pending: bool,
    unlisted_before: list[str],
    added: list[str],
) -> None:
    """Skip new unknown kernel interfaces while a radio's status is pending."""
    # The last poll, before temp_radio1 was switched off.
    ubus_client.coordinator = MagicMock()
    ubus_client.coordinator.data.wireless_interfaces = [
        WirelessInterface(name="phy1-ap0", section="default_radio1"),
        WirelessInterface(name="phy1-ap1", section="temp_radio1"),
        WirelessInterface(name="phy1-ap2", section="guest_radio1"),
        *(WirelessInterface(name=name) for name in unlisted_before),
    ]
    uci = {
        "radio1": {".type": "wifi-device", "band": "5g"},
        "default_radio1": _section("radio1", "Main"),
        "temp_radio1": _section("radio1", "Temp", disabled="1"),
        "guest_radio1": _section("radio1", "Guest"),
    }
    # temp_radio1 was just disabled: netifd already lists Guest as phy1-ap1,
    # but hostapd still runs it as phy1-ap2.
    status = {
        "radio0": {"pending": False, "interfaces": []},
        "radio1": {
            "pending": pending,
            "interfaces": [
                _iface("default_radio1", "Main", "phy1-ap0"),
                _iface("guest_radio1", "Guest", "phy1-ap1"),
            ],
        },
    }
    # phy1-ap3 is a BSS netifd never lists, here first in iwinfo's order.
    bsses = {
        name: {
            "ssid": ssid,
            "bssid": f"02:00:00:00:00:0{name[-1]}",
            "frequency": 5180,
        }
        for name, ssid in (
            ("phy1-ap3", "Open"),
            ("phy1-ap0", "Main"),
            ("phy1-ap1", "Temp"),
            ("phy1-ap2", "Guest"),
        )
    }

    router = _router(uci, status, bsses, rejected)
    with patch.object(ubus_client, "_call", side_effect=router):
        interfaces = await ubus_client.get_wireless_interfaces()

    assert [w.name for w in interfaces if not w.section] == added
    assert {w.section for w in interfaces if w.section} == {
        "default_radio1",
        "temp_radio1",
        "guest_radio1",
    }


@pytest.mark.asyncio
async def test_rejected_wireless_state_change_is_logged(
    ubus_client: UbusClient, caplog: pytest.LogCaptureFixture
) -> None:
    """The ubus error behind a rejected switch toggle reaches the log."""

    async def call(obj: str, method: str, params: dict[str, Any] | None = None):
        if (obj, method) == ("uci", "set"):
            raise UbusError("Access denied")
        return {}

    with patch.object(ubus_client, "_call", side_effect=call):
        assert not await ubus_client.set_wireless_enabled("radio0", False)
        assert not await ubus_client.set_wireless_network_enabled(
            "default_radio0", "radio0", True, disable_radio=False
        )

    assert caplog.text.count("Access denied") == 2
