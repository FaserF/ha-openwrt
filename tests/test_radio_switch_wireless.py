"""Tests for wireless SSID switches and radio coordination."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.exceptions import HomeAssistantError

from custom_components.openwrt.api.base import OpenWrtData, WirelessInterface
from custom_components.openwrt.switch import OpenWrtWirelessSwitch


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("other_interface_enabled", "expected_disable_radio"),
    [(False, True), (True, False)],
)
async def test_disabling_ssid_powers_down_only_an_unused_radio(
    other_interface_enabled: bool,
    expected_disable_radio: bool,
) -> None:
    """Power down a radio only after its last configured SSID is disabled."""
    target = WirelessInterface(
        name="phy0-ap0",
        section="main",
        ssid="Main",
        radio="radio0",
        interface_enabled=True,
        radio_enabled=True,
    )
    sibling = WirelessInterface(
        name="phy0-ap1",
        section="guest",
        ssid="Guest",
        radio="radio0",
        interface_enabled=other_interface_enabled,
        radio_enabled=True,
    )
    coordinator = MagicMock()
    coordinator.data = OpenWrtData(wireless_interfaces=[target, sibling])
    coordinator.async_request_refresh = AsyncMock()
    coordinator.hass.async_create_task = MagicMock(
        side_effect=lambda task: task.close()
    )
    client = MagicMock()
    client.set_wireless_network_enabled = AsyncMock(return_value=True)
    switch = OpenWrtWirelessSwitch(
        coordinator,
        MagicMock(entry_id="test_entry", unique_id="router_id"),
        client,
        target.name,
        target.ssid,
        section_id=target.section,
        radio=target.radio,
    )
    assert switch.is_on is True

    await switch.async_turn_off()

    client.set_wireless_network_enabled.assert_awaited_once_with(
        "main",
        "radio0",
        False,
        disable_radio=expected_disable_radio,
        ssid="Main",
    )
    assert target.interface_enabled is False
    assert target.enabled is False
    assert target.radio_enabled is not expected_disable_radio
    assert switch.is_on is False


@pytest.mark.asyncio
async def test_enabling_ssid_also_enables_its_radio() -> None:
    """Restore the physical radio whenever an SSID is enabled."""
    wifi = WirelessInterface(
        name="phy1-ap0",
        section="main_5g",
        ssid="Main",
        radio="radio1",
        interface_enabled=False,
        radio_enabled=False,
    )
    coordinator = MagicMock()
    coordinator.data = OpenWrtData(wireless_interfaces=[wifi])
    coordinator.async_request_refresh = AsyncMock()
    coordinator.hass.async_create_task = MagicMock(
        side_effect=lambda task: task.close()
    )
    client = MagicMock()
    client.set_wireless_network_enabled = AsyncMock(return_value=True)
    switch = OpenWrtWirelessSwitch(
        coordinator,
        MagicMock(entry_id="test_entry", unique_id="router_id"),
        client,
        wifi.name,
        wifi.ssid,
        section_id=wifi.section,
        radio=wifi.radio,
    )
    assert switch.is_on is False

    await switch.async_turn_on()

    client.set_wireless_network_enabled.assert_awaited_once_with(
        "main_5g",
        "radio1",
        True,
        disable_radio=False,
        ssid="Main",
    )
    assert wifi.interface_enabled is True
    assert wifi.enabled is True
    assert wifi.radio_enabled is True
    assert switch.is_on is True


@pytest.mark.asyncio
async def test_enabling_ssid_recomputes_enabled_sibling_state() -> None:
    """Restore configured sibling SSIDs when their shared radio is enabled."""
    target = WirelessInterface(
        name="phy1-ap0",
        section="main_5g",
        ssid="Main",
        radio="radio1",
        enabled=False,
        interface_enabled=False,
        radio_enabled=False,
    )
    sibling = WirelessInterface(
        name="phy1-ap1",
        section="guest_5g",
        ssid="Guest",
        radio="radio1",
        enabled=False,
        interface_enabled=True,
        radio_enabled=False,
    )
    coordinator = MagicMock()
    coordinator.data = OpenWrtData(wireless_interfaces=[target, sibling])
    coordinator.async_request_refresh = AsyncMock()
    coordinator.hass.async_create_task = MagicMock(
        side_effect=lambda task: task.close()
    )
    client = MagicMock()
    client.set_wireless_network_enabled = AsyncMock(return_value=True)
    switch = OpenWrtWirelessSwitch(
        coordinator,
        MagicMock(entry_id="test_entry", unique_id="router_id"),
        client,
        target.name,
        target.ssid,
        section_id=target.section,
        radio=target.radio,
    )

    await switch.async_turn_on()

    assert target.enabled is True
    assert sibling.enabled is True


@pytest.mark.asyncio
async def test_rejected_ssid_change_preserves_coordinator_state() -> None:
    """Do not optimistically update an SSID after a rejected command."""
    wifi = WirelessInterface(
        name="wlan0",
        section="main",
        radio="radio0",
        interface_enabled=True,
        radio_enabled=True,
    )
    coordinator = MagicMock()
    coordinator.router_id = "router_id"
    coordinator.data = OpenWrtData(wireless_interfaces=[wifi])
    client = MagicMock()
    client.set_wireless_network_enabled = AsyncMock(return_value=False)
    switch = OpenWrtWirelessSwitch(
        coordinator,
        MagicMock(entry_id="test_entry", unique_id="router_id"),
        client,
        wifi.name,
        "Main",
        section_id=wifi.section,
        radio=wifi.radio,
    )

    with pytest.raises(HomeAssistantError):
        await switch.async_turn_off()

    assert wifi.interface_enabled is True
    assert wifi.radio_enabled is True


@pytest.mark.asyncio
async def test_section_matched_ssid_gets_optimistic_update() -> None:
    """Update an SSID whose runtime name differs from its UCI section."""
    wifi = WirelessInterface(
        name="wlan0",
        section="main",
        radio="radio0",
        interface_enabled=True,
        radio_enabled=True,
    )
    coordinator = MagicMock()
    coordinator.router_id = "router_id"
    coordinator.data = OpenWrtData(wireless_interfaces=[wifi])
    coordinator.async_request_refresh = AsyncMock()
    coordinator.hass.async_create_task = MagicMock(
        side_effect=lambda task: task.close()
    )
    client = MagicMock()
    client.set_wireless_network_enabled = AsyncMock(return_value=True)
    switch = OpenWrtWirelessSwitch(
        coordinator,
        MagicMock(entry_id="test_entry", unique_id="router_id"),
        client,
        "main",
        "Main",
        section_id="main",
        radio="radio0",
    )

    await switch.async_turn_off()

    assert wifi.interface_enabled is False
    assert wifi.enabled is False


@pytest.mark.asyncio
async def test_empty_radio_does_not_modify_unrelated_interfaces() -> None:
    """Do not update radio state on interfaces when switch has no radio assigned."""
    wifi_target = WirelessInterface(
        name="wlan0",
        section="main",
        radio=None,
        interface_enabled=True,
        radio_enabled=True,
        enabled=True,
    )
    wifi_unrelated = WirelessInterface(
        name="wlan1",
        section="guest",
        radio=None,
        interface_enabled=True,
        radio_enabled=True,
        enabled=True,
    )
    coordinator = MagicMock()
    coordinator.router_id = "router_id"
    coordinator.data = OpenWrtData(wireless_interfaces=[wifi_target, wifi_unrelated])
    coordinator.async_request_refresh = AsyncMock()
    coordinator.hass.async_create_task = MagicMock(
        side_effect=lambda task: task.close()
    )
    client = MagicMock()
    client.set_wireless_enabled = AsyncMock(return_value=True)
    switch = OpenWrtWirelessSwitch(
        coordinator,
        MagicMock(entry_id="test_entry", unique_id="router_id"),
        client,
        "main",
        "Main",
        section_id="main",
        radio="",
    )

    await switch.async_turn_off()

    assert wifi_target.interface_enabled is False
    assert wifi_target.enabled is False
    assert wifi_unrelated.interface_enabled is True
    assert wifi_unrelated.enabled is True
    assert wifi_unrelated.radio_enabled is True


@pytest.mark.asyncio
async def test_wireless_switch_passes_ssid_to_client() -> None:
    """Ensure OpenWrtWirelessSwitch forwards ssid to client."""
    wifi = WirelessInterface(
        name="wifinet6",
        section=None,
        radio="radio1",
        ssid="Guest_Network",
        interface_enabled=True,
        radio_enabled=True,
    )
    coordinator = MagicMock()
    coordinator.router_id = "router_id"
    coordinator.data = OpenWrtData(wireless_interfaces=[wifi])
    coordinator.async_request_refresh = AsyncMock()
    coordinator.hass.async_create_task = MagicMock(
        side_effect=lambda task: task.close()
    )
    client = MagicMock()
    client.set_wireless_network_enabled = AsyncMock(return_value=True)
    switch = OpenWrtWirelessSwitch(
        coordinator,
        MagicMock(entry_id="test_entry", unique_id="router_id"),
        client,
        wifi.name,
        wifi.ssid,
        radio=wifi.radio,
    )

    await switch.async_turn_off()

    client.set_wireless_network_enabled.assert_called_once_with(
        "wifinet6",
        "radio1",
        False,
        disable_radio=True,
        ssid="Guest_Network",
    )


@pytest.mark.asyncio
async def test_wireless_switch_prioritizes_section_id_over_ifname() -> None:
    """Match UCI section ID before volatile ifname on wireless switches (#227)."""
    shared_ifname = WirelessInterface(
        name="phy0-ap0",
        section="guest_24g",
        radio="radio0",
        ssid="Guest",
        interface_enabled=False,
        radio_enabled=True,
    )
    primary_section = WirelessInterface(
        name="phy0-ap1",
        section="default_radio0",
        radio="radio0",
        ssid="Main",
        interface_enabled=True,
        radio_enabled=True,
    )
    coordinator = MagicMock()
    coordinator.router_id = "router_id"
    coordinator.data = OpenWrtData(wireless_interfaces=[shared_ifname, primary_section])
    coordinator.async_request_refresh = AsyncMock()
    coordinator.hass.async_create_task = MagicMock(
        side_effect=lambda task: task.close()
    )
    client = MagicMock()
    client.set_wireless_network_enabled = AsyncMock(return_value=True)
    entry = MagicMock(entry_id="test_entry", unique_id="router_id")
    entry.options = {}
    switch = OpenWrtWirelessSwitch(
        coordinator,
        entry,
        client,
        "phy0-ap0",
        "Main",
        radio="radio0",
        section_id="default_radio0",
    )

    assert switch.is_on is True
    await switch.async_turn_off()
    assert primary_section.interface_enabled is False
    assert shared_ifname.interface_enabled is False
