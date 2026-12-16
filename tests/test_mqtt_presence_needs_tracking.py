"""MQTT presence only feeds device trackers, so it follows the Device Tracking toggle."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from custom_components.openwrt.config_flow import (
    OpenWrtConfigFlow,
    OpenWrtOptionsFlow,
)
from custom_components.openwrt.const import (
    CONF_MQTT_PRESENCE,
    CONF_TRACK_DEVICES,
    DOMAIN,
)


@pytest.fixture
def entry() -> MagicMock:
    entry = MagicMock()
    entry.entry_id = "test_entry"
    entry.data = {
        CONF_HOST: "192.0.2.1",
        CONF_USERNAME: "root",
        CONF_PASSWORD: "password",
    }
    entry.options = {}
    return entry


async def test_config_flow_skips_mqtt_presence_without_tracking(
    hass: HomeAssistant,
) -> None:
    """Unticking Device Tracking creates the entry without offering MQTT presence."""
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow._data = {CONF_HOST: "192.0.2.1"}
    flow._packages = MagicMock()
    created = {"type": "create_entry"}

    with (
        patch.object(flow, "_create_entry", AsyncMock(return_value=created)) as create,
        patch.object(flow, "async_step_mqtt_presence", AsyncMock()) as mqtt_step,
    ):
        result = await flow.async_step_packages({CONF_TRACK_DEVICES: False})

    assert result is created
    create.assert_awaited_once()
    mqtt_step.assert_not_awaited()
    assert flow._data[CONF_TRACK_DEVICES] is False


async def test_config_flow_keeps_device_selection_with_tracking(
    hass: HomeAssistant,
) -> None:
    """With Device Tracking on, the flow still goes to the device selection."""
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow._data = {CONF_HOST: "192.0.2.1"}
    flow._packages = MagicMock()

    with patch.object(
        flow, "async_step_selective_tracking", AsyncMock(return_value="next")
    ) as selective:
        result = await flow.async_step_packages({CONF_TRACK_DEVICES: True})

    assert result == "next"
    selective.assert_awaited_once()


@pytest.mark.parametrize(
    ("options", "shown"),
    [
        ({}, True),
        ({CONF_TRACK_DEVICES: True}, True),
        ({CONF_TRACK_DEVICES: False}, False),
        # Still shown while on, so it can be turned off.
        ({CONF_TRACK_DEVICES: False, CONF_MQTT_PRESENCE: True}, True),
    ],
)
async def test_options_init_offers_mqtt_presence_only_with_tracking(
    hass: HomeAssistant, entry: MagicMock, options: dict, shown: bool
) -> None:
    entry.options = options
    flow = OpenWrtOptionsFlow(entry)
    flow.hass = hass

    result = await flow.async_step_init()

    fields = {str(key) for key in result["data_schema"].schema}
    assert (CONF_MQTT_PRESENCE in fields) is shown


@pytest.mark.parametrize("deployed", [True, False])
async def test_options_turning_tracking_off_turns_mqtt_presence_off(
    hass: HomeAssistant, entry: MagicMock, deployed: bool, run_step
) -> None:
    """Turning Device Tracking off removes MQTT presence from the router."""
    entry.options = {CONF_TRACK_DEVICES: True, CONF_MQTT_PRESENCE: deployed}
    flow = OpenWrtOptionsFlow(entry)
    flow.hass = hass
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {
        "coordinator": MagicMock(_device_history={})
    }

    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_remove_mqtt_presence",
            AsyncMock(return_value=(True, None)),
        ) as remove,
        patch(
            "custom_components.openwrt.config_flow.create_client",
            return_value=AsyncMock(),
        ),
        patch(
            "custom_components.openwrt.config_flow.translation.async_get_translations",
            AsyncMock(return_value={}),
        ),
    ):
        result = await flow.async_step_init({})
        assert result["step_id"] == "options_permissions"
        result = await flow.async_step_options_permissions({"acknowledge": True})
        assert result["step_id"] == "options_packages"
        result = await run_step(
            flow, flow.async_step_options_packages({CONF_TRACK_DEVICES: False})
        )

    assert result["type"] in ("create_entry", "CREATE_ENTRY")
    assert result["data"][CONF_TRACK_DEVICES] is False
    assert result["data"][CONF_MQTT_PRESENCE] is False
    assert remove.called is deployed
