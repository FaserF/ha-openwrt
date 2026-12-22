"""Tests for OpenWrt X-Ray WebSocket API snapshot payload."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from custom_components.openwrt import ws_api
from custom_components.openwrt.const import DATA_COORDINATOR, DOMAIN


async def test_ws_xray_snapshot_nulls_missing_metrics(hass) -> None:
    """Missing CPU/RAM/firmware serialize as None instead of fake zeros."""
    entry = MagicMock()
    entry.entry_id = "e1"
    entry.title = "AX3600"
    entry.data = {"host": "192.0.2.1"}
    hass.config_entries = MagicMock()
    hass.config_entries.async_entries.return_value = [entry]

    coord = SimpleNamespace(
        last_update_success=True,
        data=SimpleNamespace(
            device_info=SimpleNamespace(
                hostname="AX3600",
                model="",
                firmware_version="",
                release_version="",
                release_revision="",
                uptime=1000,
            ),
            system_resources=SimpleNamespace(
                cpu_usage=0.0,
                load_1min=0.0,
                load_5min=0.0,
                load_15min=0.0,
                memory_total=0,
                memory_used=0,
                memory_available=0,
                memory_used_percent=0.0,
                uptime=1000,
                temperature=None,
                conntrack_count=0,
                conntrack_max=0,
            ),
            permissions=SimpleNamespace(read_system=True, read_devices=False),
            wireless_interfaces=[],
            network_interfaces=[],
            services=[],
            all_connected_devices=[],
            connected_devices=[],
            dhcp_leases=[
                SimpleNamespace(
                    mac="AA:BB:CC:DD:EE:FF", ip="192.0.2.50", hostname="phone"
                )
            ],
            ip_neighbors=[],
        ),
    )
    hass.data = {DOMAIN: {"e1": {DATA_COORDINATOR: coord}}}
    conn = MagicMock()

    await getattr(ws_api.ws_xray_snapshot, '__wrapped__', ws_api.ws_xray_snapshot)(
        hass, conn, {"id": 42, "type": "openwrt/xray_snapshot"}
    )

    conn.send_result.assert_called_once()
    _, payload = conn.send_result.call_args.args
    router = payload["routers"][0]
    assert router["cpu_load"] is None
    assert router["mem_pct"] is None
    assert router["firmware"] is None
    assert router["model"] is None
    assert router["uptime"] == 1000
    assert router["capabilities"]["read_devices"] is False
    assert len(payload["clients"]) == 1
    assert payload["clients"][0]["source"] == "lease"
    assert payload["clients"][0]["mac"] == "aa:bb:cc:dd:ee:ff"
    assert payload["clients"][0]["signal"] is None


async def test_ws_xray_snapshot_populates_station_wifi_and_services(hass) -> None:
    """Real station, Wi-Fi, and service entries serialize accurately."""
    entry = MagicMock()
    entry.entry_id = "e2"
    entry.title = "Main"
    entry.data = {"host": "198.51.100.1"}
    hass.config_entries = MagicMock()
    hass.config_entries.async_entries.return_value = [entry]

    coord = SimpleNamespace(
        last_update_success=True,
        data=SimpleNamespace(
            device_info=SimpleNamespace(
                hostname="Main",
                model="Xiaomi AX3600",
                firmware_version="",
                release_version="24.10.0",
                release_revision="r28427",
                uptime=3600,
            ),
            system_resources=SimpleNamespace(
                cpu_usage=14.5,
                load_1min=0.4,
                load_5min=0.3,
                load_15min=0.2,
                memory_total=512000000,
                memory_used=256000000,
                memory_available=256000000,
                memory_used_percent=0.0,
                uptime=3600,
                temperature=49.5,
                conntrack_count=412,
                conntrack_max=16384,
            ),
            permissions=SimpleNamespace(
                read_system=True, read_devices=True, read_wireless=True
            ),
            wireless_interfaces=[
                SimpleNamespace(
                    name="phy0-ap0",
                    ssid="HomeWiFi",
                    band="5 GHz",
                    channel=36,
                    width="80 MHz",
                    encryption="sae-mixed",
                    clients_count=1,
                    up=True,
                    enabled=True,
                    radio="radio0",
                    radio_enabled=True,
                    txpower=20,
                    htmode="HE80",
                    standard="802.11ax",
                )
            ],
            network_interfaces=[
                SimpleNamespace(
                    name="wan",
                    up=True,
                    ipv4="203.0.113.5",
                    ipv6="",
                    rx_bytes=1000,
                    tx_bytes=500,
                    rx_rate=10,
                    tx_rate=5,
                )
            ],
            services=[SimpleNamespace(name="dnsmasq", running=True, enabled=True)],
            all_connected_devices=[
                SimpleNamespace(
                    mac="11:22:33:44:55:66",
                    ip="198.51.100.10",
                    hostname="laptop",
                    interface="phy0-ap0",
                    connected=True,
                    is_wireless=True,
                    signal=-58,
                    rx_rate=866,
                    tx_rate=780,
                    rx_bytes=50000,
                    tx_bytes=20000,
                    connection_info="802.11ax",
                )
            ],
            connected_devices=[],
            dhcp_leases=[],
            ip_neighbors=[],
        ),
    )
    hass.data = {DOMAIN: {"e2": {DATA_COORDINATOR: coord}}}
    conn = MagicMock()

    await getattr(ws_api.ws_xray_snapshot, '__wrapped__', ws_api.ws_xray_snapshot)(
        hass, conn, {"id": 7, "type": "openwrt/xray_snapshot"}
    )

    _, payload = conn.send_result.call_args.args
    r = payload["routers"][0]
    assert r["firmware"] == "24.10.0 (r28427)"
    assert r["cpu_load"] == 14.5
    assert r["mem_pct"] == 50.0
    assert r["temperature"] == 49.5
    assert payload["clients"][0]["ssid"] == "HomeWiFi"
    assert payload["clients"][0]["band"] == "5 GHz"
    assert payload["clients"][0]["signal"] == -58
    assert payload["wireless"][0]["ssid"] == "HomeWiFi"
    assert payload["interfaces"][0]["name"] == "wan"
    assert payload["services"][0]["name"] == "dnsmasq"
