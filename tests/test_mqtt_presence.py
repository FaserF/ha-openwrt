"""Test the OpenWrt MQTT presence detection integration."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from custom_components.openwrt.const import (
    CONF_MQTT_BROKER,
    CONF_MQTT_PASSWORD,
    CONF_MQTT_PORT,
    CONF_MQTT_PRESENCE,
    CONF_MQTT_USERNAME,
    CONF_MQTT_ZONE,
    CONF_REDEPLOY_MQTT,
    DOMAIN,
)
from custom_components.openwrt.device_tracker import async_setup_entry
from custom_components.openwrt.flows.helpers import PASSWORD_UNCHANGED


@pytest.fixture
@pytest.fixture
def mock_config_entry():
    """Mock config entry."""
    entry = MagicMock()
    entry.entry_id = "test_entry"
    entry.unique_id = "11:22:33:44:55:66"
    entry.data = {
        CONF_HOST: "192.168.1.1",
        CONF_USERNAME: "root",
        CONF_PASSWORD: "password",
    }
    entry.options = {}
    entry.add_to_hass = MagicMock()
    return entry


async def test_device_tracker_skips_when_mqtt_enabled(
    hass: HomeAssistant, mock_config_entry
) -> None:
    """Test that device tracker platform skips setup if MQTT presence is enabled."""
    mock_config_entry.options = {CONF_MQTT_PRESENCE: True}

    mock_coordinator = MagicMock()
    hass.data[DOMAIN] = {mock_config_entry.entry_id: {"coordinator": mock_coordinator}}

    with patch("custom_components.openwrt.device_tracker._LOGGER.info") as mock_info:
        await async_setup_entry(hass, mock_config_entry, AsyncMock())

        mock_info.assert_called_once_with(
            "MQTT Presence Detection enabled, skipping standard device trackers for %s",
            "192.168.1.1",
        )


async def test_config_flow_mqtt_steps(
    hass: HomeAssistant, mock_config_entry, run_step
) -> None:
    """Test the MQTT presence configuration steps in the config flow."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow._data = {CONF_HOST: "192.168.1.1"}
    from custom_components.openwrt.api.base import OpenWrtPermissions

    flow._permissions = OpenWrtPermissions(write_mqtt=True)

    # 1. Show MQTT presence form
    result = await flow.async_step_mqtt_presence()
    assert result["type"].lower() == "form"
    assert result["step_id"] == "mqtt_presence"

    # 2. Submit MQTT presence details
    user_input = {
        CONF_MQTT_PRESENCE: True,
        CONF_MQTT_BROKER: "192.168.1.10",
        CONF_MQTT_PORT: 1883,
        CONF_MQTT_USERNAME: "user",
        CONF_MQTT_PASSWORD: "pass",
    }

    # Mock coordinator for permissions check
    hass.data.setdefault(DOMAIN, {})[mock_config_entry.entry_id] = {
        "coordinator": MagicMock(data=MagicMock(permissions=MagicMock(write_mqtt=True)))
    }
    created_entry_result = MagicMock()
    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_deploy_mqtt_presence",
            return_value=(True, None),
        ) as mock_deploy,
        patch(
            "custom_components.openwrt.config_flow.create_client",
            return_value=AsyncMock(),
        ),
    ):
        result = await flow.async_step_mqtt_presence(user_input)
        assert result["step_id"] == "mqtt_zone"

        # 3. Submit Zone selection
        with patch.object(
            flow, "async_create_entry", return_value=created_entry_result
        ) as mock_create_entry:
            result = await run_step(
                flow, flow.async_step_mqtt_zone({"mqtt_zone": "zone.work"})
            )

            assert mock_deploy.called
            assert mock_create_entry.called
            # Verify options passed to async_create_entry includes CONF_MQTT_ZONE
            assert (
                mock_create_entry.call_args.kwargs["options"][CONF_MQTT_ZONE]
                == "zone.work"
            )


async def test_options_flow_mqtt_redeploy(
    hass: HomeAssistant, mock_config_entry, run_step
) -> None:
    """Test the MQTT presence re-deployment in options flow."""
    from custom_components.openwrt.config_flow import OpenWrtOptionsFlow

    # Register the mock entry in hass
    mock_config_entry.add_to_hass(hass)

    flow = OpenWrtOptionsFlow(mock_config_entry)
    flow.hass = hass

    # Submit redeploy option
    user_input = {
        CONF_REDEPLOY_MQTT: True,
        CONF_MQTT_PRESENCE: True,
    }

    # Mock coordinator for permissions check
    mock_coord = MagicMock(
        data=MagicMock(permissions=MagicMock(write_mqtt=True)),
        _device_history={},
    )
    hass.data.setdefault(DOMAIN, {})[mock_config_entry.entry_id] = {
        "coordinator": mock_coord
    }
    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_deploy_mqtt_presence",
            return_value=(True, None),
        ) as mock_deploy,
        patch(
            "custom_components.openwrt.config_flow.create_client",
            return_value=AsyncMock(),
        ),
        patch(
            "custom_components.openwrt.config_flow.translation.async_get_translations",
            AsyncMock(return_value={}),
        ),
    ):
        result = await flow.async_step_init(user_input)

        # Should have gone to mqtt_presence form first to confirm/update details
        assert result["step_id"] == "options_mqtt_presence"

        # Submit the details
        result = await flow.async_step_options_mqtt_presence(user_input)
        assert result["step_id"] == "options_mqtt_zone"

        # Submit Zone selection -> goes to permissions / select devices
        result = await flow.async_step_options_mqtt_zone({"mqtt_zone": "zone.home"})
        assert result["step_id"] == "options_permissions"

        # Submit permissions -> packages
        result = await flow.async_step_options_permissions({"acknowledge": True})
        assert result["step_id"] == "options_packages"

        # Submit packages -> select devices
        result = await flow.async_step_options_packages({"track_devices": True})
        assert result["step_id"] == "options_select_devices"

        # Submit whitelist selection -> triggers deploy and finishes
        result = await run_step(
            flow,
            flow.async_step_options_select_devices(
                {"tracked_devices": ["11:22:33:44:55:66"]}
            ),
        )
        assert mock_deploy.called


async def test_options_flow_consider_home_change_triggers_redeploy(
    hass: HomeAssistant, mock_config_entry, run_step
) -> None:
    """Test that changing consider_home when MQTT is enabled auto-redeploys scripts to router."""
    from custom_components.openwrt.config_flow import OpenWrtOptionsFlow
    from custom_components.openwrt.const import CONF_CONSIDER_HOME

    mock_config_entry.options = {
        CONF_MQTT_PRESENCE: True,
        CONF_CONSIDER_HOME: 180,
    }
    mock_config_entry.add_to_hass(hass)

    flow = OpenWrtOptionsFlow(mock_config_entry)
    flow.hass = hass

    user_input = {
        CONF_MQTT_PRESENCE: True,
        CONF_CONSIDER_HOME: 300,
    }

    mock_coord = MagicMock(
        data=MagicMock(permissions=MagicMock(write_mqtt=True)),
        _device_history={},
    )
    hass.data.setdefault(DOMAIN, {})[mock_config_entry.entry_id] = {
        "coordinator": mock_coord
    }
    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_deploy_mqtt_presence",
            return_value=(True, None),
        ) as mock_deploy,
        patch(
            "custom_components.openwrt.config_flow.create_client",
            return_value=AsyncMock(),
        ),
        patch(
            "custom_components.openwrt.config_flow.translation.async_get_translations",
            AsyncMock(return_value={}),
        ),
    ):
        result = await flow.async_step_init(user_input)
        assert result["step_id"] == "options_mqtt_presence"

        result = await flow.async_step_options_mqtt_presence(user_input)
        assert result["step_id"] == "options_mqtt_zone"

        result = await flow.async_step_options_mqtt_zone({"mqtt_zone": "zone.home"})
        assert result["step_id"] == "options_permissions"

        result = await flow.async_step_options_permissions({"acknowledge": True})
        assert result["step_id"] == "options_packages"

        result = await flow.async_step_options_packages({"track_devices": True})
        assert result["step_id"] == "options_select_devices"

        result = await run_step(
            flow,
            flow.async_step_options_select_devices(
                {"tracked_devices": ["11:22:33:44:55:66"]}
            ),
        )
        assert mock_deploy.called
        # Verify consider_home parameter passed to async_deploy_mqtt_presence was 300
        assert mock_deploy.call_args.args[4] == 300


async def test_options_flow_mqtt_removal(
    hass: HomeAssistant, mock_config_entry, run_step
) -> None:
    """Test disabling MQTT presence defers removal to finalization."""
    from custom_components.openwrt.config_flow import OpenWrtOptionsFlow

    mock_config_entry.options = {CONF_MQTT_PRESENCE: True}
    mock_config_entry.add_to_hass(hass)

    flow = OpenWrtOptionsFlow(mock_config_entry)
    flow.hass = hass

    mock_coord = MagicMock(
        data=MagicMock(permissions=MagicMock(write_mqtt=True)),
        _device_history={},
    )
    hass.data.setdefault(DOMAIN, {})[mock_config_entry.entry_id] = {
        "coordinator": mock_coord
    }

    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_remove_mqtt_presence",
            AsyncMock(return_value=(True, None)),
        ) as mock_remove,
        patch(
            "custom_components.openwrt.config_flow.create_client",
            return_value=AsyncMock(),
        ),
        patch(
            "custom_components.openwrt.config_flow.translation.async_get_translations",
            AsyncMock(return_value={}),
        ),
    ):
        # 1. Disable MQTT in init
        result = await flow.async_step_init({CONF_MQTT_PRESENCE: False})
        assert result["step_id"] == "options_permissions"
        assert not mock_remove.called

        # 2. Advance to packages
        result = await flow.async_step_options_permissions({"acknowledge": True})
        assert result["step_id"] == "options_packages"
        assert not mock_remove.called

        # 3. Finalize from packages step
        result = await run_step(
            flow, flow.async_step_options_packages({"track_devices": False})
        )
        assert result["type"] in ("create_entry", "CREATE_ENTRY")
        assert mock_remove.called


async def test_options_flow_mqtt_disable_in_substep(
    hass: HomeAssistant, mock_config_entry, run_step
) -> None:
    """Test disabling MQTT presence in options_mqtt_presence sub-step correctly removes presence."""
    from custom_components.openwrt.config_flow import OpenWrtOptionsFlow

    stored = "kept-" + mock_config_entry.entry_id
    mock_config_entry.options = {CONF_MQTT_PRESENCE: True, CONF_MQTT_PASSWORD: stored}
    mock_config_entry.add_to_hass(hass)

    flow = OpenWrtOptionsFlow(mock_config_entry)
    flow.hass = hass

    mock_coord = MagicMock(
        data=MagicMock(permissions=MagicMock(write_mqtt=True)),
        _device_history={},
    )
    hass.data.setdefault(DOMAIN, {})[mock_config_entry.entry_id] = {
        "coordinator": mock_coord
    }

    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_remove_mqtt_presence",
            AsyncMock(return_value=(True, None)),
        ) as mock_remove,
        patch(
            "custom_components.openwrt.config_flow.create_client",
            return_value=AsyncMock(),
        ),
        patch(
            "custom_components.openwrt.config_flow.translation.async_get_translations",
            AsyncMock(return_value={}),
        ),
    ):
        # Trigger redeploy to enter sub-step options_mqtt_presence
        result = await flow.async_step_init(
            {CONF_MQTT_PRESENCE: True, CONF_REDEPLOY_MQTT: True}
        )
        assert result["step_id"] == "options_mqtt_presence"

        # Disable MQTT in sub-step
        # The form's password field still holds the placeholder.
        result = await flow.async_step_options_mqtt_presence(
            {CONF_MQTT_PRESENCE: False, CONF_MQTT_PASSWORD: PASSWORD_UNCHANGED}
        )
        assert result["step_id"] == "options_permissions"
        assert not mock_remove.called

        # Finalize
        result = await flow.async_step_options_permissions({"acknowledge": True})
        result = await run_step(
            flow, flow.async_step_options_packages({"track_devices": False})
        )
        assert result["type"] in ("create_entry", "CREATE_ENTRY")
        assert result["data"][CONF_MQTT_PASSWORD] == stored
        assert mock_remove.called


async def test_options_flow_mqtt_removal_failure(
    hass: HomeAssistant, mock_config_entry, run_step
) -> None:
    """Test that failed removal stops entry creation and shows retry form."""
    from custom_components.openwrt.config_flow import OpenWrtOptionsFlow

    mock_config_entry.options = {CONF_MQTT_PRESENCE: True}
    mock_config_entry.add_to_hass(hass)

    flow = OpenWrtOptionsFlow(mock_config_entry)
    flow.hass = hass

    mock_coord = MagicMock(
        data=MagicMock(permissions=MagicMock(write_mqtt=True)),
        _device_history={},
    )
    hass.data.setdefault(DOMAIN, {})[mock_config_entry.entry_id] = {
        "coordinator": mock_coord
    }

    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_remove_mqtt_presence",
            AsyncMock(return_value=(False, "SSH Connection Refused")),
        ) as mock_remove,
        patch(
            "custom_components.openwrt.config_flow.create_client",
            return_value=AsyncMock(),
        ),
        patch(
            "custom_components.openwrt.config_flow.translation.async_get_translations",
            AsyncMock(return_value={}),
        ),
    ):
        result = await flow.async_step_init({CONF_MQTT_PRESENCE: False})
        result = await flow.async_step_options_permissions({"acknowledge": True})
        result = await run_step(
            flow, flow.async_step_options_packages({"track_devices": False})
        )

        assert result["step_id"] == "options_remove_failed"
        assert mock_remove.called
