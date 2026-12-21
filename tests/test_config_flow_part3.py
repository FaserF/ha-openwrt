"""Test the OpenWrt config flow."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# Mocking constants to ensure consistency
CONF_HOST = "host"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONNECTION_TYPE_UBUS = "ubus"
CONF_MQTT_PRESENCE = "mqtt_presence"


@pytest.fixture(autouse=True)
@pytest.fixture(autouse=True)
def bypass_setup_fixture():
    """Prevent setup."""
    with patch(
        "custom_components.openwrt.async_setup_entry",
        return_value=True,
    ):
        yield


def _mock_configured_router(hass, data, host="192.168.1.2"):
    """Register a configured router entry whose coordinator holds data."""
    from custom_components.openwrt.const import DATA_COORDINATOR, DOMAIN

    entry = MagicMock()
    entry.data = {CONF_HOST: host}
    entry.entry_id = "main_router"
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {
        DATA_COORDINATOR: MagicMock(data=data),
    }
    return patch.object(hass.config_entries, "async_entries", return_value=[entry])


def _router_discovery(step: str) -> MagicMock:
    """Return discovery info for the router at 192.168.1.1 from one source."""
    info = MagicMock()
    if step == "ssdp":
        info.ssdp_location = "http://192.168.1.1:5000/rootDesc.xml"
        info.upnp = {"serialNumber": "D4BC52123456"}
    elif step == "dhcp":
        info.ip = "192.168.1.1"
        info.hostname = "OpenWrt"
        info.macaddress = "D4BC52123456"
    else:
        info.host = "192.168.1.1"
        info.name = "OpenWrt._luci._tcp.local."
        info.properties = {"mac": "D4:BC:52:12:34:56"}
    return info


async def test_run_repair_lets_abort_through(hass, run_step) -> None:
    """An already configured router aborts the flow instead of failing the repair."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    class AbortFlow(Exception):  # stands in for HA's, which tests mock
        pass

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow._data = {"host": "192.0.2.1", "connection_type": "luci_rpc"}

    ssh = MagicMock()
    ssh.connect = AsyncMock(return_value=True)
    ssh.disconnect = AsyncMock()
    ssh.execute_command = AsyncMock(return_value="")
    with (
        patch(
            "custom_components.openwrt.flows.provisioning.SshClient",
            return_value=ssh,
        ),
        patch(
            "custom_components.openwrt.flows.provisioning.asyncio.sleep",
            new_callable=AsyncMock,
        ),
        patch.object(
            flow, "_test_connection", new_callable=AsyncMock, return_value=None
        ),
        patch.object(
            flow,
            "_async_set_unique_id_and_check",
            new_callable=AsyncMock,
            side_effect=AbortFlow("already_configured"),
        ),
        pytest.raises(AbortFlow),
    ):
        await run_step(flow, flow.async_step_run_repair())


async def test_ssdp_discovery(hass) -> None:
    """Test successful SSDP discovery and duplicate host abort."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {}

    discovery_info = MagicMock()
    discovery_info.ssdp_location = "http://192.168.1.1:5000/rootDesc.xml"
    discovery_info.upnp = {
        "serialNumber": "02:00:00:12:34:56",
        "friendlyName": "OpenWrt router",
    }

    with (
        patch(
            "custom_components.openwrt.config_flow.OpenWrtConfigFlow._async_probe_router",
        ) as mock_probe,
        patch(
            "custom_components.openwrt.config_flow.OpenWrtConfigFlow.async_set_unique_id",
        ) as mock_set_uid,
        patch(
            "custom_components.openwrt.config_flow.OpenWrtConfigFlow._async_abort_entries_match",
        ) as mock_abort_match,
    ):
        mock_probe.return_value = {
            "host": "192.168.1.1",
            "hostname": "OpenWrt",
            "capabilities": ["ubus", "ssh"],
            "method": "ubus",
        }
        result = await flow.async_step_ssdp(discovery_info)

    assert result["type"].lower() == "form"
    assert result["step_id"] == "confirm_discovery"
    mock_abort_match.assert_called_with({"host": "192.168.1.1"})
    mock_set_uid.assert_called_with("02:00:00:12:34:56")


async def test_selective_tracking_populates_saved_macs(hass) -> None:
    """Test that selective_tracking step pre-populates previously saved MAC addresses (#206)."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow
    from custom_components.openwrt.const import (
        CONF_MANUAL_TRACKED_DEVICES,
        CONF_TRACKED_DEVICES,
    )

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    saved_manual = "11:22:33:44:55:66\naa:bb:cc:dd:ee:ff"
    saved_tracked = ["11:22:33:44:55:66"]

    flow._data = {
        "host": "192.168.1.1",
        "connection_type": "ubus",
        CONF_MANUAL_TRACKED_DEVICES: saved_manual,
        CONF_TRACKED_DEVICES: saved_tracked,
    }

    mock_client = AsyncMock()
    mock_client.connect.return_value = True
    mock_client.disconnect.return_value = None
    mock_client.get_connected_devices.return_value = []
    mock_client.get_dhcp_leases.return_value = []

    with patch(
        "custom_components.openwrt.config_flow.create_client",
        return_value=mock_client,
    ):
        result = await flow.async_step_selective_tracking()
        assert result["type"].lower() == "form"
        assert result["step_id"] == "selective_tracking"

        schema = result["data_schema"].schema
        manual_key = next(
            k
            for k in schema
            if getattr(k, "schema", None) == CONF_MANUAL_TRACKED_DEVICES
        )
        tracked_key = next(
            k for k in schema if getattr(k, "schema", None) == CONF_TRACKED_DEVICES
        )

        assert manual_key.default() == saved_manual
        assert tracked_key.default() == saved_tracked


@pytest.mark.parametrize("step", ["ssdp", "dhcp", "zeroconf"])
@pytest.mark.parametrize(
    ("configured_host", "expected_updates"),
    [
        # Configured by hostname: keep it, its TLS certificate may name it
        ("openwrt.lan", None),
        # Configured by IP: follow the router to its new address
        ("192.168.1.2", {"host": "192.168.1.1"}),
        # Configured by IPv6, stored in brackets for the URL
        ("[fd00::1]", {"host": "192.168.1.1"}),
        # Not configured yet: the abort check finds no entry to update
        (None, {"host": "192.168.1.1"}),
    ],
)
async def test_discovery_keeps_configured_hostname(
    hass, step, configured_host, expected_updates
) -> None:
    """Test discovery replaces a configured IP but never a configured hostname."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {}
    entry = None
    if configured_host is not None:
        entry = MagicMock()
        entry.data = {"host": configured_host}
    hass.config_entries.async_entry_for_domain_unique_id.return_value = entry

    with (
        patch.object(flow, "_async_abort_entries_match"),
        patch.object(flow, "async_set_unique_id") as set_unique_id,
        patch.object(flow, "_abort_if_unique_id_configured") as abort,
        patch.object(flow, "_async_probe_router", return_value=None),
    ):
        result = await getattr(flow, f"async_step_{step}")(_router_discovery(step))

    assert result["reason"] == "not_openwrt"
    set_unique_id.assert_called_once_with("d4:bc:52:12:34:56")
    abort.assert_called_once_with(updates=expected_updates)
    hass.config_entries.async_entry_for_domain_unique_id.assert_called_once_with(
        "openwrt", "d4:bc:52:12:34:56"
    )
