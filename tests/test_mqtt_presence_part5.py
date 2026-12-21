"""Test the OpenWrt MQTT presence detection integration."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from custom_components.openwrt.const import (
    CONF_MQTT_BROKER,
    CONF_MQTT_PRESENCE,
)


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


async def test_reconfigure_without_presence_changes_skips_the_deploy(
    hass: HomeAssistant,
) -> None:
    """Clicking through reconfigure leaves a running deployment alone."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    entry = MagicMock()
    entry.data = {CONF_HOST: "192.0.2.1"}
    entry.options = {CONF_MQTT_PRESENCE: True, CONF_MQTT_BROKER: "192.0.2.5"}
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {"source": "reconfigure"}
    flow._data = {**entry.data, **entry.options}

    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_deploy_mqtt_presence",
        ) as deploy,
        patch.object(flow, "_get_reconfigure_entry", create=True, return_value=entry),
        patch.object(hass.config_entries, "async_update_entry") as update_entry,
        patch.object(hass.config_entries, "async_reload", AsyncMock()),
    ):
        result = await flow.async_step_do_deploy_mqtt_presence()

    assert result["reason"] == "reconfigure_successful"
    assert update_entry.call_args.kwargs["options"][CONF_MQTT_PRESENCE] is True
    deploy.assert_not_called()


def test_healthcheck_reads_the_password_from_mosquittos_options() -> None:
    """presence_mqtt.conf has no password, and argv would show it in ps."""
    from pathlib import Path

    script = (
        Path(__file__).parents[1]
        / "custom_components/openwrt/helpers/presence_templates/scripts/healthcheck.sh"
    ).read_text(encoding="utf-8")

    assert "PASS" not in script
    assert "export XDG_CONFIG_HOME" in script
