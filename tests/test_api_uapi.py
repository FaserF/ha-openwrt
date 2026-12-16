"""Unit tests for the OpenWrt uapi REST API client."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.openwrt.api.uapi import (
    UapiAuthError,
    UapiClient,
    UapiConnectionError,
)


def _make_client() -> UapiClient:
    hass = MagicMock()
    session = MagicMock()
    return UapiClient(
        hass=hass,
        session=session,
        host="192.168.1.1",
        api_token="test-token",
        port=443,
        use_ssl=True,
        verify_ssl=False,
    )


@pytest.mark.asyncio
async def test_connect_and_permissions() -> None:
    """Test connect() and check_permissions() with scoped token."""
    client = _make_client()
    client._request = AsyncMock(  # type: ignore[method-assign]
        side_effect=[
            {"status": "ok", "version": "4.1.1"},
            {"token_id": "ha", "scopes": ["*:ro", "wireless:rw", "sqm:rw"]},
        ]
    )

    assert await client.connect() is True
    assert client.connected is True

    perms = await client.check_permissions()
    assert perms.read_system is True
    assert perms.write_system is False
    assert perms.read_wireless is True
    assert perms.write_wireless is True
    assert perms.read_sqm is True
    assert perms.write_sqm is True
    assert perms.read_devices is True


@pytest.mark.asyncio
async def test_device_info_and_network_interfaces() -> None:
    """Test get_device_info() and get_network_interfaces()."""
    client = _make_client()

    async def fake_request(method: str, path: str, json_data=None):
        if path == "/system":
            return {"hostname": "AX3600", "timezone": "UTC"}
        if path == "/uapi/diagnostics":
            return {"version": "4.1.1", "uptime_seconds": 12345}
        if path == "/network/interfaces":
            return [
                {
                    "id": "lan",
                    "device": "br-lan",
                    "proto": "static",
                    "dns": ["192.168.1.1"],
                    "runtime": {
                        "up": True,
                        "available": True,
                        "effective_proto": "static",
                        "l3_device": "br-lan",
                        "uptime": 12000,
                        "ipv4_address": [{"address": "192.168.1.1", "mask": 24}],
                        "ipv6_address": [],
                    },
                }
            ]
        if path == "/network/devices":
            return [{"name": "br-lan", "macaddr": "AA:BB:CC:DD:EE:FF"}]
        return None

    client._request = AsyncMock(side_effect=fake_request)  # type: ignore[method-assign]
    client._request_optional = AsyncMock(side_effect=fake_request)  # type: ignore[method-assign]

    info = await client.get_device_info()
    assert info.hostname == "AX3600"
    assert info.uptime == 12345
    assert info.firmware_version == ""
    assert info.mac_address == "aa:bb:cc:dd:ee:ff"

    ifaces = await client.get_network_interfaces()
    assert len(ifaces) == 1
    assert ifaces[0].name == "lan"
    assert ifaces[0].up is True
    assert ifaces[0].ipv4_address == "192.168.1.1"


@pytest.mark.asyncio
async def test_wireless_dhcp_firewall_sqm() -> None:
    """Test wireless, DHCP leases, firewall rules, and SQM."""
    client = _make_client()

    async def fake_opt(method: str, path: str, json_data=None):
        if path == "/wireless/interfaces" and method == "GET":
            return [
                {
                    "id": "default_radio1",
                    "device": ["radio1"],
                    "ssid": "SmartLife",
                    "mode": "ap",
                    "encryption": "sae-mixed",
                    "disabled": False,
                    "runtime": {
                        "ifname": "phy1-ap0",
                        "bssid": "11:22:33:44:55:66",
                        "channel": 36,
                        "frequency": 5180,
                        "signal": -50,
                        "noise": -90,
                        "txpower_actual": 20,
                        "assoclist_count": 4,
                    },
                }
            ]
        if path == "/wireless/devices":
            return [{"id": "radio1", "disabled": False, "htmode": "HE80"}]
        if path == "/dhcp/leases":
            return [
                {
                    "hostname": "laptop",
                    "mac": "00:11:22:33:44:55",
                    "ip": "192.0.2.50",
                    "expires_at": 9999,
                }
            ]
        if path == "/dhcp/leases?family=v6":
            return []
        if path == "/firewall/rules" and method == "GET":
            return [
                {"id": "r_1", "name": "Allow-SSH", "enabled": True, "target": "ACCEPT"}
            ]
        if path == "/sqm/queues" and method == "GET":
            return [
                {
                    "id": "eth1",
                    "interface": "eth1",
                    "enabled": True,
                    "download": 100000,
                    "upload": 50000,
                }
            ]
        if method == "PATCH":
            return {"ok": True}
        return None

    client._request_optional = AsyncMock(side_effect=fake_opt)  # type: ignore[method-assign]

    wifis = await client.get_wireless_interfaces()
    assert len(wifis) == 1
    assert wifis[0].ssid == "SmartLife"
    assert wifis[0].clients_count == 4
    assert wifis[0].band == "5 GHz"

    leases = await client.get_dhcp_leases()
    assert len(leases) == 1
    assert leases[0].hostname == "laptop"

    rules = await client.get_firewall_rules()
    assert len(rules) == 1
    assert rules[0].section_id == "r_1"
    assert await client.set_firewall_rule_enabled("r_1", False) is True

    sqm = await client.get_sqm_status()
    assert len(sqm) == 1
    assert sqm[0].download == 100000
    assert await client.set_sqm_config("eth1", enabled=False) is True


@pytest.mark.asyncio
async def test_connect_auth_and_health_errors() -> None:
    """Test error propagation on connect()."""
    client = _make_client()
    client._request = AsyncMock(side_effect=UapiAuthError("bad token"))  # type: ignore[method-assign]
    with pytest.raises(UapiAuthError):
        await client.connect()

    client._request = AsyncMock(return_value={"status": "degraded"})  # type: ignore[method-assign]
    with pytest.raises(UapiConnectionError):
        await client.connect()


@pytest.mark.asyncio
async def test_diagnostics_fill_the_list_the_caller_passes() -> None:
    """The config flow keeps the checks done so far if the diagnostics time out."""
    client = _make_client()
    client._request_optional = AsyncMock(return_value={"status": "ok", "version": "4"})
    results: list = []

    returned = await client.perform_diagnostics(results)

    assert returned is results
    assert [r.name for r in results] == ["uapi_healthz", "uapi_diagnostics"]
