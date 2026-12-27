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
    uci: dict[str, Any], status: dict[str, Any], bsses: dict[str, dict[str, Any]]
):
    """Simulate a router's ubus replies."""

    async def call(obj: str, method: str, params: dict[str, Any] | None = None):
        if obj == "network.wireless" and method == "status":
            return status
        if obj == "uci" and method == "get":
            return {"values": uci}
        if obj == "iwinfo" and method == "devices":
            return {"devices": list(bsses)}
        if obj == "iwinfo" and method == "info":
            return bsses.get((params or {}).get("device", ""), {})
        return {}

    return call


@pytest.mark.asyncio
async def test_disabled_section_does_not_take_over_wifinet_section(
    ubus_client: UbusClient,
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

    with patch.object(ubus_client, "_call", side_effect=_router(uci, status, {})):
        interfaces = await ubus_client.get_wireless_interfaces()

    enabled = {w.section: (w.ssid, w.interface_enabled) for w in interfaces}
    assert enabled == {
        "default_radio0": ("Main", True),
        "wifinet2": ("Guest", True),
        "temp_radio0": ("Temp", False),
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("pending", "last_poll", "added"),
    [
        (True, [], []),  # a leftover of a UCI network
        (False, [], ["phy1-ap2"]),  # settled netifd: a BSS it never lists
        (True, ["phy1-ap2"], ["phy1-ap2"]),  # never listed, kept during a reload
    ],
)
async def test_leftover_bss_is_not_added_while_netifd_reconfigures(
    ubus_client: UbusClient, pending: bool, last_poll: list[str], added: list[str]
) -> None:
    """Skip new unknown kernel interfaces while the radio's status is pending."""
    ubus_client.coordinator = MagicMock()
    ubus_client.coordinator.data.wireless_interfaces = [
        WirelessInterface(name=name) for name in last_poll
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
        "radio1": {
            "pending": pending,
            "interfaces": [
                _iface("default_radio1", "Main", "phy1-ap0"),
                _iface("guest_radio1", "Guest", "phy1-ap1"),
            ],
        }
    }
    bsses = {
        f"phy1-ap{index}": {
            "ssid": ssid,
            "bssid": f"02:00:00:00:00:0{index}",
            "frequency": 5180,
        }
        for index, ssid in enumerate(("Main", "Temp", "Guest"))
    }

    with patch.object(ubus_client, "_call", side_effect=_router(uci, status, bsses)):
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
