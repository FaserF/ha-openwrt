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


async def test_full_user_flow(hass, run_step) -> None:
    """Test successful user flow with discovery and permissions."""
    from custom_components.openwrt.api.base import (
        DeviceInfo,
        OpenWrtPackages,
        OpenWrtPermissions,
    )
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    flow = OpenWrtConfigFlow()
    flow.hass = hass

    # 1. Welcome Step
    result = await flow.async_step_user()
    assert result["type"].lower() == "form"
    assert result["step_id"] == "user"

    # 2. Discovery Step (started by submitting Welcome)
    # Mock _async_probe_router to return exactly one router
    async def mock_probe_router(host, hostname=None):
        if host == "192.168.1.1":
            return {
                "host": "192.168.1.1",
                "hostname": "OpenWrt.local",
                "capabilities": ["ubus", "ssh"],
                "method": "ubus",
            }
        return None

    with (
        patch.object(flow, "_async_probe_router", side_effect=mock_probe_router),
        patch("homeassistant.components.network.async_get_adapters", return_value=[]),
    ):
        result = await run_step(flow, flow.async_step_user({"flow_type": "discovery"}))

    assert result["type"].lower() == "form"
    assert result["step_id"] == "confirm_discovery"

    # 3. Confirm Discovery Step
    result = await flow.async_step_confirm_discovery({"connection_type": "ubus"})
    assert result["type"].lower() == "form"
    assert result["step_id"] == "credentials"

    # 3. Credentials Step
    mock_client = AsyncMock()
    mock_client.connect.return_value = True
    mock_client.disconnect.return_value = None
    mock_client.get_device_info.return_value = DeviceInfo(
        hostname="OpenWrtTest",
        mac_address="AA:BB:CC:DD:EE:FF",
    )
    mock_client.check_permissions.return_value = OpenWrtPermissions(read_system=True)
    mock_client.check_packages.return_value = OpenWrtPackages(sqm_scripts=True)

    with (
        patch(
            "custom_components.openwrt.config_flow.create_client",
            return_value=mock_client,
        ),
        patch(
            "custom_components.openwrt.coordinator.create_client",
            return_value=mock_client,
        ),
        patch(
            "custom_components.openwrt.config_flow.translation.async_get_translations",
            new_callable=AsyncMock,
            return_value={},
        ),
    ):
        mock_client.user_exists.return_value = False
        result = await run_step(
            flow,
            flow.async_step_credentials(
                {"username": "root", "password": "password", "use_ssl": False},
            ),
        )

        assert result["step_id"] == "provision_user"

        # 4. Provision -> Permissions
        result = await flow.async_step_provision_user({"mode": "skip"})
        assert result["step_id"] == "permissions_ubus"

        # 5. Permissions -> Packages
        result = await flow.async_step_permissions({})
        assert result["step_id"] == "packages"

        # 6. Packages without Device Tracking -> Create Entry (no MQTT presence)
        with patch.object(flow, "_create_entry", return_value={"type": "create_entry"}):
            result = await flow.async_step_packages({})
            assert result["type"].lower() == "create_entry"

        assert flow.unique_id == "aa:bb:cc:dd:ee:ff"


async def test_full_user_flow_with_check_errors(hass, run_step) -> None:
    """Test user flow when permission and package checks fail."""
    from custom_components.openwrt.api.base import DeviceInfo
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    flow = OpenWrtConfigFlow()
    flow.hass = hass

    # 1. Welcome
    await flow.async_step_user()

    # 2. Discovery -> Credentials
    async def mock_probe_router(host, hostname=None):
        if host == "192.168.1.1":
            return {
                "host": "192.168.1.1",
                "hostname": "192.168.1.1",
                "capabilities": ["ubus"],
                "method": "ubus",
            }
        return None

    with (
        patch.object(flow, "_async_probe_router", side_effect=mock_probe_router),
        patch("homeassistant.components.network.async_get_adapters", return_value=[]),
    ):
        # Welcome -> Discovery -> Confirm
        await run_step(flow, flow.async_step_user({"flow_type": "discovery"}))
        await flow.async_step_confirm_discovery({"connection_type": "ubus"})

    # 3. Credentials
    mock_client = AsyncMock()
    mock_client.connect.return_value = True
    mock_client.disconnect.return_value = None
    mock_client.get_device_info.return_value = DeviceInfo(
        hostname="OpenWrtTest",
        mac_address="AA:BB:CC:DD:EE:FF",
    )
    mock_client.check_permissions.side_effect = Exception("Permission Error")
    mock_client.check_packages.side_effect = Exception("Package Error")

    with (
        patch(
            "custom_components.openwrt.config_flow.create_client",
            return_value=mock_client,
        ),
        patch(
            "custom_components.openwrt.coordinator.create_client",
            return_value=mock_client,
        ),
    ):
        mock_client.user_exists.return_value = False
        result = await run_step(
            flow,
            flow.async_step_credentials(
                {"username": "root", "password": "password", "use_ssl": False},
            ),
        )

    assert result["step_id"] == "provision_user"

    # 4. Provision -> MQTT Presence (skips permissions/packages because of errors)
    with patch("custom_components.openwrt.config_flow.asyncio.sleep"):
        result = await flow.async_step_provision_user({"mode": "skip"})

    assert result["step_id"] == "mqtt_presence"

    # 5. Turning it on is refused, as the permissions are unknown
    result = await flow.async_step_mqtt_presence(
        {
            CONF_MQTT_PRESENCE: True,
            "mqtt_broker": "mqtt.example.com",
            "mqtt_port": 1883,
        },
    )
    assert result["errors"] == {"base": "mqtt_permission_missing"}

    # 6. MQTT Presence off -> Create Entry
    with patch.object(flow, "_create_entry", return_value={"type": "create_entry"}):
        result = await flow.async_step_mqtt_presence({CONF_MQTT_PRESENCE: False})
        assert result["type"].lower() == "create_entry"

    assert flow.unique_id == "aa:bb:cc:dd:ee:ff"


async def test_config_flow_default_connection_type(hass, run_step) -> None:
    """Test that the default connection type is LuCI RPC."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow
    from custom_components.openwrt.const import CONNECTION_TYPE_LUCI_RPC

    flow = OpenWrtConfigFlow()
    flow.hass = hass

    # 1. Welcome
    await flow.async_step_user()

    # 2. Discovery (submitted Welcome, mock no routers found)
    with (
        patch("asyncio.open_connection", side_effect=ConnectionRefusedError()),
        patch("homeassistant.components.network.async_get_adapters", return_value=[]),
    ):
        result = await run_step(flow, flow.async_step_user({"flow_type": "discovery"}))

    # Should land in manual_entry (fallback for no discovery)
    assert result["type"].lower() == "form"
    assert result["step_id"] == "manual_entry"

    # Check schema for default connection type
    schema = result["data_schema"]
    for key in schema.schema:
        if key == "connection_type":
            assert key.default() == CONNECTION_TYPE_LUCI_RPC
            break
    else:
        pytest.fail("connection_type not found in schema")


async def test_multi_router_selection(hass, run_step) -> None:
    """Test selection screen when multiple routers are found."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    flow = OpenWrtConfigFlow()
    flow.hass = hass

    # 1. Welcome
    await flow.async_step_user()

    # 2. Discovery -> Finds 2 routers
    mock_writer = AsyncMock()
    mock_writer.close = MagicMock()
    mock_writer.wait_closed = AsyncMock()

    async def side_effect(host, port):
        # Allow two hosts to be reachable
        if host in ["192.168.1.1", "192.168.0.1"]:
            return AsyncMock(), mock_writer
        raise ConnectionRefusedError()

    with (
        patch("asyncio.open_connection", side_effect=side_effect),
        patch(
            "socket.gethostbyaddr",
            side_effect=[("Router1", [], []), ("Router2", [], [])],
        ),
        patch(
            "custom_components.openwrt.config_flow.OpenWrtConfigFlow._async_probe_openwrt",
            return_value=[CONNECTION_TYPE_UBUS],
        ),
        patch(
            "custom_components.openwrt.config_flow.OpenWrtConfigFlow._async_check_reachable",
            return_value=True,
        ),
        patch("homeassistant.components.network.async_get_adapters", return_value=[]),
    ):
        result = await run_step(flow, flow.async_step_user({"flow_type": "discovery"}))

    assert result["type"].lower() == "form"
    assert result["step_id"] == "select_device"

    # 3. Selection Step
    # The label is now more complex: "Router1 (192.168.1.1) - UBUS [Available: ubus, ssh]"
    # But for the form submission, we only need the value (IP)
    result = await flow.async_step_select_device({"device": "192.168.1.1"})
    assert result["step_id"] == "confirm_discovery"
    result = await flow.async_step_confirm_discovery({"connection_type": "ubus"})
    assert result["step_id"] == "credentials"


async def test_discovery_probes_hosts_known_to_configured_routers(
    hass, run_step
) -> None:
    """Test the scan probes only LAN hosts known to configured routers."""
    from custom_components.openwrt.api.base import OpenWrtData
    from custom_components.openwrt.api.models.network import (
        DhcpLease,
        IpNeighbor,
    )
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    data = OpenWrtData(
        dhcp_leases=[DhcpLease(hostname="ap-office", ip="172.16.0.1")],
        ip_neighbors=[
            IpNeighbor(ip="192.168.1.2"),
            IpNeighbor(ip="fe80::1"),
            IpNeighbor(ip="8.8.8.8"),
            IpNeighbor(ip="127.0.0.1"),
            IpNeighbor(ip="169.254.1.1"),
            IpNeighbor(ip=""),
        ],
    )
    probed: list[str] = []

    async def mock_probe_router(host, hostname=None):
        probed.append(host)
        if host == "172.16.0.1":
            return {
                "host": host,
                "hostname": "ap-office",
                "capabilities": ["ubus"],
                "method": "ubus",
            }
        return None

    with (
        _mock_configured_router(hass, data),
        patch.object(flow, "_async_probe_router", side_effect=mock_probe_router),
        patch("homeassistant.components.network.async_get_adapters", return_value=[]),
    ):
        result = await run_step(flow, flow.async_step_user({"flow_type": "discovery"}))

    # The default gateways plus the leased host; the configured router itself,
    # IPv6, public, loopback, link-local and empty addresses are skipped
    assert sorted(probed) == sorted(
        ["192.168.1.1", "192.168.0.1", "10.0.0.1", "172.16.0.1"]
    )
    assert result["step_id"] == "confirm_discovery"
    assert flow._discovered_routers[0]["host"] == "172.16.0.1"


async def test_discovery_caps_hosts_known_to_configured_routers(hass) -> None:
    """Test the scan does not probe an unbounded number of known hosts."""
    from custom_components.openwrt.api.base import OpenWrtData
    from custom_components.openwrt.api.models.network import IpNeighbor
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow
    from custom_components.openwrt.flows.discovery import MAX_KNOWN_HOSTS_TO_PROBE

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    data = OpenWrtData(
        ip_neighbors=[IpNeighbor(ip=f"10.0.1.{i}") for i in range(2, 254)],
    )

    with (
        _mock_configured_router(hass, data),
        patch("homeassistant.components.network.async_get_adapters", return_value=[]),
    ):
        hosts = await flow._async_get_potential_hosts()

    assert len(hosts) == 3 + MAX_KNOWN_HOSTS_TO_PROBE


async def test_discovery_only_guesses_gateways_on_enabled_lan_adapters(hass) -> None:
    """Test loopback, link-local and disabled (e.g. Docker) adapters are skipped."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    def adapter(name, address, enabled):
        return {
            "name": name,
            "enabled": enabled,
            "ipv4": [{"address": address, "network_prefix": 24}],
            "ipv6": [],
        }

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    adapters = [
        adapter("lo", "127.0.0.1", True),
        adapter("eth0", "192.0.2.15", True),
        adapter("eth1", "169.254.83.107", True),
        adapter("docker0", "198.51.100.1", False),
    ]

    with patch(
        "homeassistant.components.network.async_get_adapters", return_value=adapters
    ):
        hosts = await flow._async_get_potential_hosts()

    assert hosts == {
        "192.168.1.1",
        "192.168.0.1",
        "10.0.0.1",
        "192.0.2.1",
        "192.0.2.254",
    }
