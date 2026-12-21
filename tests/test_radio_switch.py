"""Tests for physical wireless radio switches."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.exceptions import HomeAssistantError

from custom_components.openwrt.api.base import OpenWrtData, WirelessInterface
from custom_components.openwrt.switch import (
    OpenWrtRadioSwitch,
    OpenWrtWirelessSwitch,
    _add_wireless_switches,
    async_setup_entry,
)


@pytest.mark.asyncio
async def test_setup_removes_only_orphaned_radio_switches(hass) -> None:
    """Remove radio switches whose physical radio is no longer discovered."""
    coordinator = MagicMock()
    coordinator.data = OpenWrtData(
        wireless_interfaces=[WirelessInterface(name="phy0-ap0", radio="radio0")]
    )
    coordinator.async_add_listener = MagicMock()
    coordinator._device_history = {}

    entry = MagicMock(entry_id="test_entry")
    entry.data = {}
    entry.options = {}
    entry.async_on_unload = MagicMock()
    hass.data = {
        "openwrt": {entry.entry_id: {"coordinator": coordinator, "client": MagicMock()}}
    }
    hass.add_job = MagicMock(side_effect=lambda callback: callback())

    active = MagicMock(
        domain="switch",
        entity_id="switch.radio0",
        unique_id="test_entry_radio_radio0",
    )
    orphaned = MagicMock(
        domain="switch",
        entity_id="switch.radio1",
        unique_id="test_entry_radio_radio1",
    )
    registry = MagicMock()
    with (
        patch("custom_components.openwrt.switch.er.async_get", return_value=registry),
        patch(
            "custom_components.openwrt.switch.er.async_entries_for_config_entry",
            return_value=[active, orphaned],
        ),
    ):
        await async_setup_entry(hass, entry, MagicMock())

    registry.async_remove.assert_called_once_with("switch.radio1")


@pytest.mark.asyncio
async def test_radio_switches_are_deduplicated_and_control_radio() -> None:
    """Expose and control each physical radio exactly once."""
    coordinator = MagicMock()
    coordinator.data = OpenWrtData(
        wireless_interfaces=[
            WirelessInterface(
                name="phy0-ap0",
                radio="radio0",
                band="2.4 GHz",
                radio_enabled=True,
            ),
            WirelessInterface(
                name="phy0-ap1",
                radio="radio0",
                band="2.4 GHz",
                radio_enabled=True,
            ),
            WirelessInterface(
                name="phy1-ap0",
                radio="radio1",
                band="5 GHz",
                radio_enabled=False,
            ),
        ]
    )
    coordinator.interface_to_stable_id = {}
    coordinator.router_id = "router_id"
    coordinator.async_request_refresh = AsyncMock()
    coordinator.hass.async_create_task = MagicMock(
        side_effect=lambda task: task.close()
    )

    entry = MagicMock(entry_id="test_entry", unique_id="stale_router_id")
    client = MagicMock()
    client.set_radio_enabled = AsyncMock(return_value=True)
    entities = []

    router_dev = MagicMock(id="router_dev_id")
    radio_dev = MagicMock(id="radio0_dev_id")
    registry = MagicMock()

    def mock_get_dev(identifiers):
        if ("openwrt", "router_id_radio_radio0") in identifiers:
            return radio_dev
        return router_dev

    registry.async_get_device.side_effect = mock_get_dev

    with (
        patch("homeassistant.helpers.device_registry.async_get", return_value=registry),
        patch("custom_components.openwrt.switch.DeviceInfo", side_effect=dict),
    ):
        _add_wireless_switches(coordinator, entry, client, entities, set())

    radios = [entity for entity in entities if isinstance(entity, OpenWrtRadioSwitch)]
    assert [entity._attr_unique_id for entity in radios] == [
        "test_entry_radio_radio0",
        "test_entry_radio_radio1",
    ]
    assert [entity.is_on for entity in radios] == [True, False]
    assert {entity._attr_device_info["name"] for entity in radios} == {
        "2.4 GHz",
        "5 GHz",
    }
    assert {entity._attr_name for entity in radios} == {"Physical radio"}

    radio0_entities = [
        entity
        for entity in entities
        if isinstance(entity, (OpenWrtRadioSwitch, OpenWrtWirelessSwitch))
        and getattr(entity, "_radio", None) == "radio0"
    ]
    assert len(radio0_entities) == 3
    assert next(iter(radios[0]._attr_device_info["identifiers"])) == (
        "openwrt",
        "router_id_radio_radio0",
    )
    assert radios[0]._attr_device_info["parent_device_id"] == "router_dev_id"
    ssid_entities = [
        entity
        for entity in radio0_entities
        if isinstance(entity, OpenWrtWirelessSwitch)
    ]
    assert {
        next(iter(entity._attr_device_info["identifiers"])) for entity in ssid_entities
    } == {
        ("openwrt", "router_id_ap_phy0-ap0"),
        ("openwrt", "router_id_ap_phy0-ap1"),
    }
    assert {
        entity._attr_device_info["parent_device_id"] for entity in ssid_entities
    } == {"router_dev_id"}

    await radios[1].async_turn_on()

    client.set_radio_enabled.assert_awaited_once_with("radio1", True)
    assert all(
        wifi.radio_enabled
        for wifi in coordinator.data.wireless_interfaces
        if wifi.radio == "radio1"
    )


@pytest.mark.asyncio
async def test_radio_change_recomputes_combined_ssid_state() -> None:
    """Keep each SSID's combined state aligned with radio and interface state."""
    active = WirelessInterface(
        name="phy0-ap0",
        radio="radio0",
        enabled=True,
        interface_enabled=True,
        radio_enabled=True,
    )
    disabled = WirelessInterface(
        name="phy0-ap1",
        radio="radio0",
        enabled=False,
        interface_enabled=False,
        radio_enabled=True,
    )
    coordinator = MagicMock()
    coordinator.router_id = "router_id"
    coordinator.data = OpenWrtData(wireless_interfaces=[active, disabled])
    coordinator.async_request_refresh = AsyncMock()
    coordinator.hass.async_create_task = MagicMock(
        side_effect=lambda task: task.close()
    )
    client = MagicMock()
    client.set_radio_enabled = AsyncMock(return_value=True)
    switch = OpenWrtRadioSwitch(
        coordinator,
        MagicMock(entry_id="test_entry", unique_id="router_id"),
        client,
        "radio0",
        "2.4 GHz",
    )

    await switch.async_turn_off()
    assert active.enabled is False
    assert disabled.enabled is False

    await switch.async_turn_on()
    assert active.enabled is True
    assert disabled.enabled is False


@pytest.mark.asyncio
async def test_rejected_radio_change_preserves_coordinator_state() -> None:
    """Do not optimistically update a radio after a rejected command."""
    wifi = WirelessInterface(name="wlan0", radio="radio0", radio_enabled=True)
    coordinator = MagicMock()
    coordinator.router_id = "router_id"
    coordinator.data = OpenWrtData(wireless_interfaces=[wifi])
    client = MagicMock()
    client.set_radio_enabled = AsyncMock(return_value=False)
    switch = OpenWrtRadioSwitch(
        coordinator,
        MagicMock(entry_id="test_entry", unique_id="router_id"),
        client,
        "radio0",
        "2.4 GHz",
    )

    with pytest.raises(HomeAssistantError):
        await switch.async_turn_off()

    assert wifi.radio_enabled is True


@pytest.mark.asyncio
async def test_setup_does_not_remove_wireless_switches_when_interfaces_empty(
    hass,
) -> None:
    """Do not remove wireless or radio switches when wireless_interfaces is empty at boot."""
    coordinator = MagicMock()
    coordinator.data = OpenWrtData(wireless_interfaces=[])
    coordinator.async_add_listener = MagicMock()
    coordinator._device_history = {}

    entry = MagicMock(entry_id="test_entry")
    entry.data = {}
    entry.options = {}
    entry.async_on_unload = MagicMock()
    hass.data = {
        "openwrt": {entry.entry_id: {"coordinator": coordinator, "client": MagicMock()}}
    }
    hass.add_job = MagicMock(side_effect=lambda callback: callback())

    active_radio = MagicMock(
        domain="switch",
        entity_id="switch.radio0",
        unique_id="test_entry_radio_radio0",
    )
    active_wireless = MagicMock(
        domain="switch",
        entity_id="switch.ssid_main",
        unique_id="test_entry_wireless_wifinet0",
    )
    registry = MagicMock()
    with (
        patch("custom_components.openwrt.switch.er.async_get", return_value=registry),
        patch(
            "custom_components.openwrt.switch.er.async_entries_for_config_entry",
            return_value=[active_radio, active_wireless],
        ),
    ):
        await async_setup_entry(hass, entry, MagicMock())

    # Neither switch should be removed because wireless interfaces are not known yet
    registry.async_remove.assert_not_called()
