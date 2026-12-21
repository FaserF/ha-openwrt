"""Test selective device tracking in OpenWrt coordinator."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.openwrt.api.base import (
    ConnectedDevice,
    DhcpLease,
    OpenWrtData,
    SystemResources,
)
from custom_components.openwrt.const import (
    CONF_TRACKED_DEVICES,
    DATA_COORDINATOR,
    DOMAIN,
)
from custom_components.openwrt.coordinator import OpenWrtDataCoordinator


def _tracked_device_options(flow_result_selector) -> dict[str, str]:
    """Return the {value: label} mapping offered by the tracked devices selector."""
    options = flow_result_selector.call_args.kwargs["options"]
    return {opt["value"]: opt["label"] for opt in options}


def _make_options_flow(all_connected_devices, device_history, tracked):
    """Build an options flow wired to a coordinator with the given state."""
    from custom_components.openwrt.config_flow import OpenWrtOptionsFlow

    config_entry = MagicMock()
    config_entry.entry_id = "test_entry"
    config_entry.options = {CONF_TRACKED_DEVICES: tracked}

    coordinator = MagicMock()
    coordinator.data = OpenWrtData(all_connected_devices=all_connected_devices)
    coordinator._device_history = device_history

    hass = MagicMock()
    hass.data = {DOMAIN: {config_entry.entry_id: {DATA_COORDINATOR: coordinator}}}

    flow = OpenWrtOptionsFlow(config_entry)
    flow.hass = hass
    return flow


def _coordinator(hass, entry_id, store_factory, client=None):
    entry = MagicMock()
    entry.options = {}
    entry.data = {"host": "192.168.1.1"}
    entry.entry_id = entry_id
    with patch(
        "custom_components.openwrt.coordinator.storage.Store",
        side_effect=store_factory,
    ):
        return OpenWrtDataCoordinator(hass, entry, client or AsyncMock())


def test_resolve_client_name_falls_back_to_mac() -> None:
    """With nothing known anywhere the MAC remains the name."""
    from custom_components.openwrt.helpers import resolve_client_name

    hass = MagicMock()
    hass.data = {DOMAIN: {}}
    assert resolve_client_name(hass, "00:bb:cc:dd:ee:21", None) == "00:bb:cc:dd:ee:21"


@pytest.mark.asyncio
async def test_hostname_registry_persisted_and_reloaded() -> None:
    """The registry must survive a restart, available before any poll.

    Device records are named when entities are created during entry setup. An
    AP that starts before the DHCP router has polled would otherwise register
    its devices under bare MACs, and HA does not rewrite them afterwards.
    """
    hass = MagicMock()
    hass.loop = MagicMock()
    hass.loop.time = MagicMock(return_value=123456789.0)
    hass.data = {}

    config_entry = MagicMock()
    config_entry.options = {}
    config_entry.data = {"host": "192.168.1.1"}
    config_entry.entry_id = "router1"

    mock_client = AsyncMock()
    mock_client.connected = True
    mock_client.get_all_data.return_value = OpenWrtData(
        system_resources=SystemResources(uptime=100),
        connected_devices=[
            ConnectedDevice(
                mac="00:bb:cc:dd:ee:02",
                hostname="roaming-phone",
                interface="br-lan",
                is_wireless=True,
            ),
        ],
        dhcp_leases=[],
        network_interfaces=[],
        wireless_interfaces=[],
    )

    saved: dict[str, dict] = {}

    def _make_store(_hass, _ver, key):
        st = MagicMock()
        st.async_load = AsyncMock(return_value=saved.get(key))
        st.async_save = AsyncMock(
            side_effect=lambda d, k=key: saved.update({k: dict(d)})
        )
        return st

    with patch(
        "custom_components.openwrt.coordinator.storage.Store", side_effect=_make_store
    ):
        coordinator = OpenWrtDataCoordinator(hass, config_entry, mock_client)
        await coordinator._async_update_data()

    # The shared store is keyed globally, not per entry.
    assert "openwrt_hostnames" in saved
    assert saved["openwrt_hostnames"]["00:bb:cc:dd:ee:02"] == "roaming-phone"

    # A second HA run: an AP starts up with no data of its own and must still
    # see the name before its first poll returns anything.
    hass2 = MagicMock()
    hass2.loop = MagicMock()
    hass2.loop.time = MagicMock(return_value=123456789.0)
    hass2.data = {}

    ap_entry = MagicMock()
    ap_entry.options = {}
    ap_entry.data = {"host": "192.168.1.3"}
    ap_entry.entry_id = "router3"

    ap_client = AsyncMock()
    ap_client.connected = True
    ap_client.get_all_data.return_value = OpenWrtData(
        system_resources=SystemResources(uptime=100),
        # The AP sees the association but resolves no hostname.
        connected_devices=[
            ConnectedDevice(
                mac="00:bb:cc:dd:ee:02",
                hostname="",
                interface="br-lan",
                is_wireless=True,
            ),
        ],
        dhcp_leases=[],
        network_interfaces=[],
        wireless_interfaces=[],
    )

    with patch(
        "custom_components.openwrt.coordinator.storage.Store", side_effect=_make_store
    ):
        ap_coord = OpenWrtDataCoordinator(hass2, ap_entry, ap_client)
        await ap_coord._async_load_hostname_registry()
        # Registry is populated before any device data has been processed.
        assert (
            hass2.data[DOMAIN]["hostname_registry"]["00:bb:cc:dd:ee:02"]
            == "roaming-phone"
        )


@pytest.mark.asyncio
async def test_hostname_registry_loaded_only_once() -> None:
    """A second entry must reuse the dict, not swap it out mid-flight."""
    hass = MagicMock()
    hass.data = {DOMAIN: {"hostname_registry": {"aa:bb:cc:dd:ee:ff": "existing"}}}

    config_entry = MagicMock()
    config_entry.options = {}
    config_entry.data = {"host": "192.168.1.1"}
    config_entry.entry_id = "router2"

    with patch("custom_components.openwrt.coordinator.storage.Store") as mock_store:
        mock_store.return_value.async_load = AsyncMock(
            return_value={"11:22:33:44:55:66": "should-not-load"}
        )
        mock_store.return_value.async_save = AsyncMock()
        coordinator = OpenWrtDataCoordinator(hass, config_entry, AsyncMock())
        original = hass.data[DOMAIN]["hostname_registry"]
        await coordinator._async_load_hostname_registry()

    assert hass.data[DOMAIN]["hostname_registry"] is original
    assert "11:22:33:44:55:66" not in hass.data[DOMAIN]["hostname_registry"]


def test_registry_entries_are_normalized_and_validated() -> None:
    """Stored records are normalized on the way in.

    Consumers look up lowercase MACs, so an uppercase stored key would silently
    never resolve, and "*" must never become a label.
    """
    from custom_components.openwrt.coordinator import _clean_hostname_entry

    assert _clean_hostname_entry("00:BB:CC:DD:EE:20", "Phone") == (
        "00:bb:cc:dd:ee:20",
        "Phone",
    )
    assert _clean_hostname_entry(" 00:bb:cc:dd:ee:20 ", " Phone ") == (
        "00:bb:cc:dd:ee:20",
        "Phone",
    )
    # Rejected: placeholder, empty, non-string, and anything not a MAC.
    assert _clean_hostname_entry("00:bb:cc:dd:ee:20", "*") is None
    assert _clean_hostname_entry("00:bb:cc:dd:ee:20", "") is None
    assert _clean_hostname_entry("00:bb:cc:dd:ee:20", None) is None
    assert _clean_hostname_entry("devices", {"a": 1}) is None
    assert _clean_hostname_entry("last_version", "2.4.6") is None
    assert _clean_hostname_entry(None, "Phone") is None


@pytest.mark.asyncio
async def test_registry_load_normalizes_persisted_keys() -> None:
    """A persisted uppercase key must still resolve for lowercase lookups."""
    hass = MagicMock()
    hass.data = {}
    stored = {
        "00:BB:CC:DD:EE:20": "Upper-Cased",
        "00:bb:cc:dd:ee:21": "*",
        "not-a-mac": "junk",
    }

    def factory(_h, _v, key):
        st = MagicMock()
        st.async_load = AsyncMock(return_value=stored if "hostnames" in key else None)
        st.async_save = AsyncMock()
        return st

    coord = _coordinator(hass, "router1", factory)
    await coord._async_load_hostname_registry()

    registry = hass.data[DOMAIN]["hostname_registry"]
    assert registry == {"00:bb:cc:dd:ee:20": "Upper-Cased"}


@pytest.mark.asyncio
async def test_history_envelope_is_decoded_before_seeding() -> None:
    """History is persisted in two shapes; the envelope must not be taken raw.

    Assigning it raw would make "devices" and "last_version" look like device
    MACs and would seed nothing.
    """
    hass = MagicMock()
    hass.loop = MagicMock()
    hass.loop.time = MagicMock(return_value=123456789.0)
    hass.data = {}

    envelope = {
        "devices": {
            "00:bb:cc:dd:ee:20": {"hostname": "roaming-phone", "last_seen": 1.0},
        },
        "last_version": "2.4.6",
    }
    saved: dict[str, dict] = {}

    def factory(_h, _v, key):
        st = MagicMock()
        st.async_load = AsyncMock(return_value=None if "hostnames" in key else envelope)
        st.async_save = AsyncMock(
            side_effect=lambda d, k=key: saved.update({k: dict(d)})
        )
        return st

    client = AsyncMock()
    client.connected = True
    client.get_all_data.return_value = OpenWrtData(
        system_resources=SystemResources(uptime=100),
        connected_devices=[],
        dhcp_leases=[],
        network_interfaces=[],
        wireless_interfaces=[],
    )

    coord = _coordinator(hass, "router1", factory, client)
    await coord._async_update_data()

    # Envelope keys must not have become device history entries.
    assert "devices" not in coord._device_history
    assert "last_version" not in coord._device_history
    assert "00:bb:cc:dd:ee:20" in coord._device_history

    registry = hass.data[DOMAIN]["hostname_registry"]
    assert registry["00:bb:cc:dd:ee:20"] == "roaming-phone"
    # Seed-only names are persisted, not just held in memory.
    assert saved["openwrt_hostnames"]["00:bb:cc:dd:ee:20"] == "roaming-phone"


@pytest.mark.asyncio
async def test_hostname_store_is_shared_between_entries() -> None:
    """Separate Store objects on one key can interleave writes; use one."""
    hass = MagicMock()
    hass.data = {}

    def factory(_h, _v, key):
        st = MagicMock(name=key)
        st.async_load = AsyncMock(return_value=None)
        st.async_save = AsyncMock()
        return st

    a = _coordinator(hass, "router1", factory)
    b = _coordinator(hass, "router2", factory)

    assert a._hostname_store is b._hostname_store
    # The per-entry history stores stay distinct.
    assert a._store is not b._store


@pytest.mark.asyncio
async def test_registry_save_failure_does_not_break_update() -> None:
    """A storage error must not fail the whole coordinator refresh."""
    hass = MagicMock()
    hass.loop = MagicMock()
    hass.loop.time = MagicMock(return_value=123456789.0)
    hass.data = {}

    def factory(_h, _v, key):
        st = MagicMock()
        st.async_load = AsyncMock(return_value=None)
        if "hostnames" in key:
            st.async_save = AsyncMock(side_effect=OSError("disk full"))
        else:
            st.async_save = AsyncMock()
        return st

    client = AsyncMock()
    client.connected = True
    client.get_all_data.return_value = OpenWrtData(
        system_resources=SystemResources(uptime=100),
        connected_devices=[
            ConnectedDevice(
                mac="00:bb:cc:dd:ee:20",
                hostname="roaming-phone",
                interface="br-lan",
                is_wireless=True,
            ),
        ],
        dhcp_leases=[],
        network_interfaces=[],
        wireless_interfaces=[],
    )

    coord = _coordinator(hass, "router1", factory, client)
    data = await coord._async_update_data()

    # Update still succeeded and the in-memory registry is correct.
    assert data is not None
    assert hass.data[DOMAIN]["hostname_registry"]["00:bb:cc:dd:ee:20"] == (
        "roaming-phone"
    )


def test_resolve_client_name_never_returns_placeholder() -> None:
    """ "*" must never survive as a label, even with an empty registry."""
    from custom_components.openwrt.helpers import resolve_client_name

    hass = MagicMock()
    hass.data = {DOMAIN: {"hostname_registry": {}}}
    mac = "00:bb:cc:dd:ee:20"
    assert resolve_client_name(hass, mac, "*") == mac
    assert resolve_client_name(hass, mac, None) == mac
    assert resolve_client_name(hass, mac, mac.upper()) == mac
    assert resolve_client_name(hass, mac, "real-name") == "real-name"


@pytest.mark.asyncio
async def test_coordinator_whitelist_case_normalization() -> None:
    """Test that whitelist matches regardless of case in CONF_TRACKED_DEVICES."""
    hass = MagicMock()
    hass.loop = MagicMock()
    hass.loop.time = MagicMock(return_value=123456789.0)

    config_entry = MagicMock()
    # Uppercase MAC in whitelist
    config_entry.options = {CONF_TRACKED_DEVICES: ["00:BB:CC:DD:EE:01"]}
    config_entry.data = {"host": "192.168.1.1"}
    config_entry.entry_id = "test_entry"

    mock_client = AsyncMock()
    mock_client.connected = True

    raw_data = OpenWrtData(
        system_resources=SystemResources(uptime=100),
        connected_devices=[
            ConnectedDevice(
                mac="00:bb:cc:dd:ee:01",
                hostname="device1",
                interface="br-lan",
                is_wireless=True,
            ),
            ConnectedDevice(
                mac="00:bb:cc:dd:ee:02",
                hostname="device2",
                interface="br-lan",
                is_wireless=True,
            ),
        ],
        dhcp_leases=[
            DhcpLease(mac="00:bb:cc:dd:ee:01", hostname="device1", ip="192.168.1.10"),
            DhcpLease(mac="00:bb:cc:dd:ee:02", hostname="device2", ip="192.168.1.11"),
        ],
        network_interfaces=[],
        wireless_interfaces=[],
    )
    mock_client.get_all_data.return_value = raw_data

    with patch("custom_components.openwrt.coordinator.storage.Store") as mock_store:
        mock_store.return_value.async_load = AsyncMock(return_value={})
        mock_store.return_value.async_save = AsyncMock()
        coordinator = OpenWrtDataCoordinator(hass, config_entry, mock_client)

    data = await coordinator._async_update_data()
    assert len(data.connected_devices) == 1
    assert data.connected_devices[0].mac == "00:bb:cc:dd:ee:01"
