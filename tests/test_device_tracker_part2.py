"""Test the OpenWrt device tracker platform."""

from __future__ import annotations

from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.const import CONF_HOST

from custom_components.openwrt.api.base import (
    ConnectedDevice,
    DhcpLease,
    OpenWrtData,
)
from custom_components.openwrt.const import (
    CONF_CONSIDER_HOME,
    CONF_TRACK_WIRED,
    CONF_TRUST_STALE_ARP,
)
from custom_components.openwrt.device_tracker import OpenWrtDeviceTracker


@pytest.fixture
@pytest.fixture
def mock_coordinator() -> MagicMock:
    """Mock coordinator."""
    coordinator = MagicMock()
    coordinator.data = OpenWrtData()
    coordinator.hass.data = {}
    return coordinator


@pytest.fixture
def mock_config_entry() -> MagicMock:
    """Mock config entry."""
    entry = MagicMock()
    entry.entry_id = "test_entry"
    entry.unique_id = "11:22:33:44:55:66"
    entry.data = {CONF_HOST: "192.168.1.1"}
    entry.options = {CONF_CONSIDER_HOME: 20}  # 20 seconds for testing
    return entry


@pytest.mark.asyncio
async def test_device_tracker_fallback_to_dhcp_lease_when_offline() -> None:
    """Test that device tracker reads hostname/ip from dhcp_leases when not in connected_devices."""
    from custom_components.openwrt.api.base import DhcpLease

    coordinator = MagicMock()
    coordinator.data = OpenWrtData(
        connected_devices=[],
        dhcp_leases=[
            DhcpLease(
                mac="aa:bb:cc:dd:ee:02",
                hostname="tablet",
                ip="192.168.1.150",
            )
        ],
    )
    coordinator.hass.data = {}
    coordinator._device_history = {}

    entry = MagicMock()
    entry.entry_id = "test_entry"
    entry.options = {}
    entry.data = {CONF_HOST: "192.168.1.1"}

    tracker = OpenWrtDeviceTracker(coordinator, entry, "aa:bb:cc:dd:ee:02")
    assert tracker.hostname == "tablet"
    assert tracker.ip_address == "192.168.1.150"
    assert tracker.name == "tablet"
    assert tracker.is_connected is False


@pytest.mark.asyncio
async def test_device_tracker_cleanup_unwhitelisted_entities() -> None:
    """Test that entities removed from whitelist are cleaned up."""
    from custom_components.openwrt.const import (
        CONF_TRACKED_DEVICES,
        DATA_COORDINATOR,
        DOMAIN,
    )
    from custom_components.openwrt.device_tracker import async_setup_entry

    hass = MagicMock()
    entry = MagicMock()
    entry.entry_id = "test_entry"
    entry.data = {CONF_HOST: "192.168.1.1"}
    entry.options = {CONF_TRACKED_DEVICES: ["aa:bb:cc:dd:ee:01"]}

    coordinator = MagicMock()
    coordinator.hass = hass
    coordinator.config_entry = entry
    coordinator.data = OpenWrtData(
        connected_devices=[],
        dhcp_leases=[],
    )
    coordinator._get_own_macs.return_value = set()
    coordinator._async_get_tracked_devices_whitelist.return_value = {
        "aa:bb:cc:dd:ee:01"
    }
    coordinator._device_history = {
        "aa:bb:cc:dd:ee:01": {"hostname": "phone1", "is_wireless": True},
        "aa:bb:cc:dd:ee:02": {"hostname": "phone2", "is_wireless": True},
    }

    hass.data = {DOMAIN: {entry.entry_id: {DATA_COORDINATOR: coordinator}}}

    mock_ent_reg = MagicMock()
    mock_entry1 = MagicMock(
        domain="device_tracker",
        entity_id="device_tracker.phone1",
        unique_id="openwrt_tracker_aa:bb:cc:dd:ee:01",
    )
    mock_entry2 = MagicMock(
        domain="device_tracker",
        entity_id="device_tracker.phone2",
        unique_id="openwrt_tracker_aa:bb:cc:dd:ee:02",
    )

    job_callbacks = []
    hass.add_job = lambda cb: job_callbacks.append(cb)

    with (
        patch(
            "custom_components.openwrt.device_tracker.er.async_get",
            return_value=mock_ent_reg,
        ),
        patch(
            "custom_components.openwrt.device_tracker.er.async_entries_for_config_entry",
            return_value=[mock_entry1, mock_entry2],
        ),
    ):
        await async_setup_entry(hass, entry, MagicMock())
        # Run the scheduled cleanup job while patched
        for cb in job_callbacks:
            cb()

    # phone2 is not in whitelist, so its entity should be removed
    mock_ent_reg.async_remove.assert_called_once_with("device_tracker.phone2")


def test_device_tracker_reboot_availability_and_retention(
    mock_coordinator: MagicMock, mock_config_entry: MagicMock
) -> None:
    """Test that entity stays available and retains connection state during router reboot."""
    mac = "aa:bb:cc:dd:ee:88"
    mock_config_entry.options = {CONF_CONSIDER_HOME: 60}
    tracker = OpenWrtDeviceTracker(mock_coordinator, mock_config_entry, mac)

    # 1. Device is connected initially
    mock_coordinator.last_update_success = True
    shared_data = mock_coordinator.hass.data.setdefault("openwrt", {})
    wireless_states = shared_data.setdefault("tracker_wireless_state", {})
    wireless_states[mac.lower()] = {
        "connected": True,
        "owner_entry_id": mock_config_entry.entry_id,
        "last_seen": datetime.now(),
    }
    tracker._handle_coordinator_update()

    assert tracker.available is True
    assert tracker.is_connected is True
    initial_seen = tracker._last_seen
    assert initial_seen is not None

    # 2. Router reboots / connection fails: coordinator update fails
    mock_coordinator.last_update_success = False
    mock_coordinator.last_successful_update = initial_seen

    # Within consider_home (30s elapsed < 60s):
    with patch("custom_components.openwrt.device_tracker.datetime") as mock_dt:
        mock_dt.now.return_value = initial_seen + timedelta(seconds=30)
        # MUST remain available and connected (no false positive unavailable/not_home)
        assert tracker.available is True
        assert tracker.is_connected is True

        # 3. Router outage exceeds consider_home (90s elapsed > 60s):
        mock_dt.now.return_value = initial_seen + timedelta(seconds=90)
        assert tracker.available is False
        assert tracker.is_connected is False


def test_device_tracker_reboot_retention_from_persistent_history(
    mock_coordinator: MagicMock, mock_config_entry: MagicMock
) -> None:
    """Test that entity recovers last_seen from history if not seen in current session."""
    import time

    mac = "aa:bb:cc:dd:ee:99"
    now_epoch = int(time.time())
    mock_config_entry.options = {CONF_CONSIDER_HOME: 120}
    mock_coordinator.last_update_success = False
    mock_coordinator._device_history = {
        mac: {"hostname": "my-phone", "last_seen": now_epoch - 30}
    }

    tracker = OpenWrtDeviceTracker(mock_coordinator, mock_config_entry, mac)

    # Even though coordinator update failed and device is not in current data,
    # history shows it was seen 30s ago (< 120s consider_home).
    assert tracker.available is True
    assert tracker.is_connected is True


def test_disconnected_wifi_client_transitions_to_not_home_with_dhcp_lease(
    mock_coordinator: MagicMock, mock_config_entry: MagicMock
) -> None:
    """Test that a disconnected Wi-Fi client transitions to not_home despite DHCP lease (#219)."""
    mac = "bc:93:07:11:22:33"
    mock_config_entry.options = {
        CONF_CONSIDER_HOME: 20,
        CONF_TRACK_WIRED: False,
        CONF_TRUST_STALE_ARP: False,
    }

    # Coordinator initial state: Wi-Fi connected
    tracker = OpenWrtDeviceTracker(mock_coordinator, mock_config_entry, mac)
    shared_data = mock_coordinator.hass.data.setdefault("openwrt", {})
    wireless_states = shared_data.setdefault("tracker_wireless_state", {})
    now = datetime.now()

    wireless_states[mac] = {
        "connected": True,
        "owner_entry_id": mock_config_entry.entry_id,
        "last_seen": now,
        "connection_type": "5GHz",
    }
    tracker._handle_coordinator_update()
    assert tracker.is_connected is True
    assert tracker._last_seen is not None
    initial_last_seen = tracker._last_seen

    # Device disconnects from Wi-Fi. It is removed from active wireless station list.
    # OpenWrt still has a DHCP lease and STALE neighbor entry for it.
    mock_coordinator.data.dhcp_leases = [
        DhcpLease(mac=mac, ip="192.168.1.50", hostname="phone", expires=3600)
    ]
    # DHCP lease in device history does not bump last_seen
    mock_coordinator._device_history[mac] = {
        "hostname": "phone",
        "last_seen": int(initial_last_seen.timestamp()),
        "is_wireless": True,
    }
    # Wi-Fi state updated by coordinator tracking mixin to connected=False
    wireless_states[mac]["connected"] = False

    # Within consider_home window (<20s): remains home
    with patch(
        "custom_components.openwrt.device_trackers.entity._get_now"
    ) as mock_get_now:
        mock_get_now.return_value = initial_last_seen + timedelta(seconds=10)
        assert tracker.is_connected is True

        # Beyond consider_home window (>20s): must transition to not_home!
        mock_get_now.return_value = initial_last_seen + timedelta(seconds=25)
        assert tracker.is_connected is False


def test_device_tracker_exposes_band_and_ssid_attributes(
    mock_coordinator: MagicMock,
) -> None:
    """Expose wireless band and SSID on tracker extra state attributes (#224)."""
    from custom_components.openwrt.device_trackers.entity import (
        compute_device_tracker_attrs,
    )

    mac = "aa:bb:cc:dd:ee:01"
    mock_coordinator.hass.data = {
        "openwrt": {
            "tracker_wireless_state": {
                mac: {
                    "connected": True,
                    "connection_type": "5 GHz",
                    "band": "5 GHz",
                    "ssid": "MainWiFi",
                }
            }
        }
    }
    device = ConnectedDevice(
        mac=mac,
        ip="192.168.1.42",
        hostname="phone",
        interface="phy1-ap0",
        is_wireless=True,
        connected=True,
    )
    attrs = compute_device_tracker_attrs(mock_coordinator, mac, device)
    assert attrs["band"] == "5 GHz"
    assert attrs["ssid"] == "MainWiFi"
