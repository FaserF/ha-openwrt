"""Test wireless discovery of the OpenWrt Ubus API client without UCI access."""

import logging
from collections.abc import Callable
from itertools import permutations
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.openwrt.api.base import (
    ConnectedDevice,
    OpenWrtData,
    WirelessInterface,
)
from custom_components.openwrt.api.ubus import UbusClient
from custom_components.openwrt.api.ubus.exceptions import (
    UbusError,
    UbusPermissionError,
)

CLIENT_MAC = "02:00:00:00:00:99"

# ifname: (ssid, frequency, bssid, number of clients), in `iwinfo devices` order
INTERFACES: dict[str, tuple[str, int, str, int]] = {
    "phy1-ap0": ("Example-Home", 2412, "02:00:00:00:01:00", 1),
    "phy0-ap1": ("Example-Home", 5180, "02:00:00:00:00:01", 2),
    "phy1-ap1": ("Example-IoT", 2412, "02:00:00:00:01:01", 3),
    "phy0-mesh0": ("example-mesh", 5180, "02:00:00:00:00:02", 1),
    "phy0-ap0": ("Example-Main", 5180, "02:00:00:00:00:00", 4),
}
HOSTAPD_INTERFACES = [name for name in INTERFACES if "mesh" not in name]
# section: (ifname, radio, options)
UCI_SECTIONS: dict[str, tuple[str, str, dict[str, str]]] = {
    "default_radio0": ("phy0-ap0", "radio0", {"mode": "ap", "ssid": "Example-Main"}),
    "wifinet2": ("phy0-ap1", "radio0", {"mode": "ap", "ssid": "Example-Home"}),
    "mesh0": ("phy0-mesh0", "radio0", {"mode": "mesh", "mesh_id": "example-mesh"}),
    "default_radio1": ("phy1-ap0", "radio1", {"mode": "ap", "ssid": "Example-Home"}),
    "wifinet3": ("phy1-ap1", "radio1", {"mode": "ap", "ssid": "Example-IoT"}),
}
RADIO_BANDS = {"radio0": "5g", "radio1": "2g"}


@pytest.fixture
def ubus_client() -> UbusClient:
    """Fixture for a connected Ubus client on a router with two radios."""
    client = UbusClient(
        MagicMock(),
        MagicMock(),
        host="192.168.1.1",
        username="ha-user",
        password="password",
    )
    client._session_id = "test_token"
    client._connected = True
    client.packages.wireless = True
    client.trust_bridge_fdb = False
    client._list_objects = AsyncMock(
        return_value=[f"hostapd.{name}" for name in HOSTAPD_INTERFACES]
    )
    return client


def router_call(
    order: tuple[str, ...] = tuple(INTERFACES),
    *,
    network_wireless: bool = False,
    uci_wireless: bool = False,
    iwinfo: bool = True,
    assoclist: dict[str, list[dict[str, Any]]] | None = None,
    hostapd_clients: dict[str, dict[str, Any]] | None = None,
    failing: tuple[str, ...] = (),
) -> Callable[..., Any]:
    """Return a `_call` replacement for the router described by INTERFACES."""

    async def call(
        object_name: str, method: str, params: dict[str, Any] | None = None
    ) -> Any:
        params = params or {}
        if method in ("assoclist", "get_clients") and (
            params.get("device") in failing
            or object_name.removeprefix("hostapd.") in failing
        ):
            raise UbusError("Ubus call failed with code 7")
        if object_name == "network.wireless":
            if not network_wireless:
                raise UbusError("Ubus call failed with code 2")
            return {
                radio: {
                    "config": {"band": band},
                    "interfaces": [
                        {"section": section, "ifname": ifname, "config": options}
                        for section, (ifname, device, options) in UCI_SECTIONS.items()
                        if device == radio
                    ],
                }
                for radio, band in RADIO_BANDS.items()
            }
        if object_name == "uci" and params.get("config") == "wireless":
            if not uci_wireless:
                raise UbusPermissionError("Access denied to ubus (code 6)")
            radios = {
                radio: {".type": "wifi-device", "band": band}
                for radio, band in RADIO_BANDS.items()
            }
            ifaces = {
                section: {".type": "wifi-iface", "device": radio, **options}
                for section, (_, radio, options) in UCI_SECTIONS.items()
            }
            return {"values": radios | ifaces}
        if object_name == "iwinfo":
            if not iwinfo:
                raise UbusError("Ubus call failed with code 4")
            if method == "devices":
                return {"devices": list(order)}
            device = params["device"]
            if device not in INTERFACES:
                raise UbusError("Ubus call failed with code 4")
            ssid, frequency, bssid, clients = INTERFACES[device]
            if method == "info":
                return {"ssid": ssid, "frequency": frequency, "bssid": bssid}
            if assoclist is not None:
                return {"results": assoclist.get(device, [])}
            return {"results": [{}] * clients}
        if object_name.startswith("hostapd."):
            device = object_name.removeprefix("hostapd.")
            if device not in HOSTAPD_INTERFACES:
                raise UbusError("Ubus call failed with code 4")
            if method == "get_status":
                ssid, frequency, *_ = INTERFACES[device]
                return {"ssid": ssid, "freq": frequency}
            return {"clients": (hostapd_clients or {}).get(device, {})}
        return {}

    return call


def summary(interfaces: list[WirelessInterface]) -> dict[str, tuple[str, str, int]]:
    """Return SSID, band and client count by interface name."""
    assert len({wifi.name for wifi in interfaces}) == len(interfaces)
    return {
        wifi.name: (wifi.ssid, wifi.band, wifi.clients_count) for wifi in interfaces
    }


EXPECTED = {
    name: (ssid, "2.4 GHz" if frequency < 3000 else "5 GHz", clients)
    for name, (ssid, frequency, _, clients) in INTERFACES.items()
}


async def test_ubus_wireless_iwinfo_only_keeps_every_interface(
    ubus_client: UbusClient,
) -> None:
    """Test that iwinfo-only interfaces don't overwrite each other (#388)."""
    for order in permutations(INTERFACES):
        with patch.object(ubus_client, "_call", router_call(order)):
            interfaces = await ubus_client.get_wireless_interfaces()

        assert summary(interfaces) == EXPECTED, order
        assert all(wifi.ifname == wifi.name for wifi in interfaces)


async def test_ubus_wireless_hostapd_only_keeps_every_interface(
    ubus_client: UbusClient,
) -> None:
    """Test that interfaces known only from hostapd keep SSID, band, clients (#388)."""
    ubus_client.coordinator = MagicMock(data=OpenWrtData())
    for client_count in (2, 1, 0):
        clients = {f"02:00:00:00:00:9{i}": {} for i in range(client_count)}
        call = router_call(iwinfo=False, hostapd_clients={"phy1-ap1": clients})
        with patch.object(ubus_client, "_call", call):
            interfaces = await ubus_client.get_wireless_interfaces()

        assert summary(interfaces) == {
            name: (*EXPECTED[name][:2], client_count if name == "phy1-ap1" else 0)
            for name in HOSTAPD_INTERFACES
        }
        # The next poll must not keep this one's count
        ubus_client.coordinator.data.wireless_interfaces = interfaces


async def test_ubus_wireless_hostapd_only_follows_changes(
    ubus_client: UbusClient,
) -> None:
    """Test that cached data doesn't undo a new SSID or band from hostapd."""
    call = router_call(iwinfo=False)
    with patch.object(ubus_client, "_call", call):
        previous = await ubus_client.get_wireless_interfaces()
    ubus_client.coordinator = MagicMock(data=OpenWrtData(wireless_interfaces=previous))

    changed = {"phy0-ap0": ("Example-Renamed", 2437, "", 0)}
    with (
        patch.dict(INTERFACES, changed),
        patch.object(ubus_client, "_call", call),
    ):
        interfaces = await ubus_client.get_wireless_interfaces()

    wifi = next(wifi for wifi in interfaces if wifi.name == "phy0-ap0")
    assert (wifi.ssid, wifi.frequency, wifi.band) == (
        "Example-Renamed",
        "2437",
        "2.4 GHz",
    )


async def test_ubus_wireless_logs_network_wireless_error(
    ubus_client: UbusClient, caplog: pytest.LogCaptureFixture
) -> None:
    """Test that the reason for skipping network.wireless is logged (#388)."""
    with (
        caplog.at_level(logging.DEBUG, logger="custom_components.openwrt"),
        patch.object(ubus_client, "_call", router_call()),
    ):
        await ubus_client.get_wireless_interfaces()

    assert "network.wireless status call failed (Ubus call failed with code 2)" in (
        caplog.text
    )


@pytest.mark.parametrize("uci_wireless", [True, False])
async def test_ubus_wireless_network_wireless_path(
    ubus_client: UbusClient, uci_wireless: bool
) -> None:
    """Test that network.wireless data is kept with the same SSID on both bands."""
    for order in permutations(INTERFACES):
        call = router_call(order, network_wireless=True, uci_wireless=uci_wireless)
        with patch.object(ubus_client, "_call", call):
            interfaces = await ubus_client.get_wireless_interfaces()

        assert summary(interfaces) == EXPECTED, order
        assert {
            wifi.section: (wifi.name, wifi.radio, wifi.mode) for wifi in interfaces
        } == {
            section: (ifname, radio, options["mode"])
            for section, (ifname, radio, options) in UCI_SECTIONS.items()
        }


async def test_ubus_wireless_uci_path_matches_by_ssid_and_band(
    ubus_client: UbusClient,
) -> None:
    """Test that UCI sections still get their own physical interface."""
    for order in permutations(INTERFACES):
        call = router_call(order, uci_wireless=True)
        with patch.object(ubus_client, "_call", call):
            interfaces = await ubus_client.get_wireless_interfaces()

        assert summary(interfaces) == EXPECTED, order
        assert {
            wifi.section: (wifi.name, wifi.radio) for wifi in interfaces if wifi.section
        } == {
            section: (ifname, radio)
            for section, (ifname, radio, options) in UCI_SECTIONS.items()
            if options["mode"] == "ap"
        }


async def _get_client(ubus_client: UbusClient, **kwargs: Any) -> ConnectedDevice:
    """Return the test client found through the given iwinfo and hostapd data."""
    with patch.object(ubus_client, "_call", router_call(**kwargs)):
        devices = await ubus_client.get_connected_devices()
    return next(dev for dev in devices if dev.mac == CLIENT_MAC)


async def test_ubus_iwinfo_only_client_has_interface_and_signal(
    ubus_client: UbusClient,
) -> None:
    """Test a client on an interface that used to be overwritten (#388)."""
    dev = await _get_client(
        ubus_client, assoclist={"phy1-ap1": [{"mac": CLIENT_MAC, "signal": -51}]}
    )

    assert dev.interface == "phy1-ap1"
    assert dev.is_wireless
    assert dev.signal == -51


@pytest.mark.parametrize(
    ("iwinfo_clients", "expected_signal"),
    [([], -58), ([{"mac": CLIENT_MAC, "signal": -51}], -51)],
)
async def test_ubus_hostapd_signal_only_fills_empty_value(
    ubus_client: UbusClient, iwinfo_clients: list[dict[str, Any]], expected_signal: int
) -> None:
    """Test that hostapd's signal never replaces the one from iwinfo (#388)."""
    dev = await _get_client(
        ubus_client,
        assoclist={"phy1-ap1": iwinfo_clients},
        hostapd_clients={"phy1-ap1": {CLIENT_MAC: {"signal": -58}}},
    )

    assert dev.interface == "phy1-ap1"
    assert dev.signal == expected_signal


@pytest.mark.parametrize("ifnames", permutations(["phy0-ap1", "phy1-ap0"]))
async def test_ubus_hostapd_signal_matches_interface_while_roaming(
    ubus_client: UbusClient, ifnames: tuple[str, str]
) -> None:
    """Test a client that two interfaces report during one poll."""
    signals = {"phy0-ap1": -70, "phy1-ap0": -40}
    ubus_client._list_objects = AsyncMock(
        return_value=[f"hostapd.{name}" for name in ifnames]
    )
    dev = await _get_client(
        ubus_client,
        order=ifnames,
        assoclist={},
        hostapd_clients={
            name: {CLIENT_MAC: {"signal": signal}} for name, signal in signals.items()
        },
    )

    assert dev.signal == signals[dev.interface]


@pytest.mark.parametrize("ifnames", permutations(["phy0-ap1", "phy1-ap0"]))
@pytest.mark.parametrize("source", ["interfaces", "hostapd", "iwinfo"])
async def test_ubus_cached_client_does_not_replace_fresh_one(
    ubus_client: UbusClient, ifnames: tuple[str, str], source: str
) -> None:
    """Test a client that left an interface whose queries fail in this poll."""
    ubus_client.coordinator = MagicMock(
        interface_to_stable_id={},
        data=OpenWrtData(
            all_connected_devices=[
                ConnectedDevice(
                    mac=CLIENT_MAC,
                    connected=True,
                    is_wireless=True,
                    interface="phy0-ap1",
                    signal=-70,
                )
            ]
        ),
    )
    ubus_client._list_objects = AsyncMock(
        return_value=[f"hostapd.{name}" for name in ifnames]
    )
    if source == "iwinfo":
        ubus_client.get_wireless_interfaces = AsyncMock(return_value=[])
        clients = {"assoclist": {"phy1-ap0": [{"mac": CLIENT_MAC, "signal": -40}]}}
    else:
        clients = {
            "assoclist": {},
            "hostapd_clients": {"phy1-ap0": {CLIENT_MAC: {"signal": -40}}},
        }
    dev = await _get_client(
        ubus_client,
        order=("phy0-ap0",) if source == "hostapd" else ifnames,
        failing=("phy0-ap1",),
        **clients,
    )

    assert (dev.interface, dev.signal) == ("phy1-ap0", -40)
