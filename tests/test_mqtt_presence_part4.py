"""Test the OpenWrt MQTT presence detection integration."""

from __future__ import annotations

import inspect
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from custom_components.openwrt.const import (
    CONF_MQTT_BROKER,
    CONF_MQTT_MANAGED,
    CONF_MQTT_PASSWORD,
    CONF_MQTT_PORT,
    CONF_MQTT_PRESENCE,
    CONF_MQTT_USERNAME,
    CONF_MQTT_ZONE,
)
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


async def test_reconfigure_turning_mqtt_presence_off_removes_it(
    hass: HomeAssistant,
) -> None:
    """Reconfigure shows MQTT presence as it is, and unticking it removes it."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    entry = MagicMock()
    entry.entry_id = "test_entry"
    entry.data = {CONF_HOST: "192.0.2.1", CONF_USERNAME: "root"}
    entry.options = {CONF_MQTT_PRESENCE: True, CONF_MQTT_BROKER: "192.0.2.10"}
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {"source": "reconfigure"}
    flow._data = {**entry.data, **entry.options}
    client = AsyncMock()

    form = await flow.async_step_mqtt_presence()
    toggle = next(k for k in form["data_schema"].schema if k == CONF_MQTT_PRESENCE)
    assert toggle.default() is True

    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_remove_mqtt_presence",
            return_value=(True, None),
        ) as remove,
        patch(
            "custom_components.openwrt.config_flow.create_client", return_value=client
        ),
        patch.object(flow, "_get_reconfigure_entry", create=True, return_value=entry),
        patch.object(hass.config_entries, "async_update_entry") as update_entry,
        patch.object(hass.config_entries, "async_reload", AsyncMock()),
    ):
        await flow.async_step_mqtt_presence({CONF_MQTT_PRESENCE: False})

    assert update_entry.call_args.kwargs["options"][CONF_MQTT_PRESENCE] is False
    remove.assert_awaited_once_with(client)


async def test_reconfigure_turning_tracking_off_removes_mqtt_presence(
    hass: HomeAssistant,
) -> None:
    """Unticking Device Tracking in reconfigure turns MQTT presence off with it."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow
    from custom_components.openwrt.const import CONF_TRACK_DEVICES

    entry = MagicMock()
    entry.data = {CONF_HOST: "192.0.2.1", CONF_USERNAME: "root"}
    entry.options = {CONF_TRACK_DEVICES: True, CONF_MQTT_PRESENCE: True}
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {"source": "reconfigure"}
    flow._data = {**entry.data, **entry.options}
    flow._packages = MagicMock()
    client = AsyncMock()

    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_remove_mqtt_presence",
            return_value=(True, None),
        ) as remove,
        patch(
            "custom_components.openwrt.config_flow.create_client", return_value=client
        ),
        patch.object(flow, "_get_reconfigure_entry", create=True, return_value=entry),
        patch.object(hass.config_entries, "async_update_entry") as update_entry,
        patch.object(hass.config_entries, "async_reload", AsyncMock()),
    ):
        await flow.async_step_packages({CONF_TRACK_DEVICES: False})

    assert update_entry.call_args.kwargs["options"][CONF_MQTT_PRESENCE] is False
    remove.assert_awaited_once_with(client)


async def test_reconfigure_failed_redeploy_keeps_running_presence(
    hass: HomeAssistant, run_step
) -> None:
    """A failed redeploy leaves a reconfigured entry's deployment alone."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    entry = MagicMock()
    entry.options = {CONF_MQTT_PRESENCE: True}
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {"source": "reconfigure"}
    flow._data = {
        CONF_HOST: "192.0.2.1",
        CONF_MQTT_PRESENCE: True,
        CONF_MQTT_ZONE: "zone.work",
    }

    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_deploy_mqtt_presence",
            return_value=(False, "FAIL: apk update"),
        ),
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_remove_mqtt_presence",
        ) as remove,
        patch(
            "custom_components.openwrt.config_flow.create_client",
            return_value=AsyncMock(),
        ),
        patch.object(flow, "_get_reconfigure_entry", create=True, return_value=entry),
    ):
        result = await run_step(flow, flow.async_step_do_deploy_mqtt_presence())

    assert result["step_id"] == "deploy_failed"
    remove.assert_not_called()


async def test_reconfigure_back_to_saved_values_after_a_failed_deploy_redeploys(
    hass: HomeAssistant, run_step
) -> None:
    """A failed try rewrote the router's settings, so the saved ones go back."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    saved = {
        CONF_MQTT_PRESENCE: True,
        CONF_MQTT_BROKER: "192.0.2.10",
        CONF_MQTT_PORT: 1883,
        CONF_MQTT_USERNAME: "router",
        CONF_MQTT_PASSWORD: "stored-mqtt-password",
        CONF_MQTT_MANAGED: False,
        CONF_MQTT_ZONE: "zone.home",
    }
    entry = MagicMock(options=saved)
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {"source": "reconfigure"}
    flow._permissions = MagicMock(write_mqtt=True)
    flow._data = {CONF_HOST: "192.0.2.1", **saved, CONF_MQTT_BROKER: "192.0.2.11"}

    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_deploy_mqtt_presence",
            side_effect=[(False, "FAIL: healthcheck"), (True, None)],
        ) as deploy,
        patch(
            "custom_components.openwrt.config_flow.create_client",
            return_value=AsyncMock(),
        ),
        patch.object(flow, "_get_reconfigure_entry", create=True, return_value=entry),
        patch.object(flow, "_create_entry", return_value="saved"),
    ):
        result = await run_step(flow, flow.async_step_do_deploy_mqtt_presence())
        assert result["step_id"] == "deploy_failed"
        # The menu's "back" option opens the MQTT presence step
        await flow.async_step_mqtt_presence(
            {
                CONF_MQTT_PRESENCE: True,
                CONF_MQTT_BROKER: "192.0.2.10",
                CONF_MQTT_PORT: 1883,
                CONF_MQTT_USERNAME: "router",
                CONF_MQTT_PASSWORD: PASSWORD_UNCHANGED,
            }
        )
        assert flow._data == {CONF_HOST: "192.0.2.1", **saved}
        result = await run_step(
            flow, flow.async_step_mqtt_zone({CONF_MQTT_ZONE: "zone.home"})
        )
        assert result == "saved"

    assert [call.args[2]["broker"] for call in deploy.call_args_list] == [
        "192.0.2.11",
        "192.0.2.10",
    ]


async def test_reconfigure_keeping_mqtt_presence_leaves_the_router_alone(
    hass: HomeAssistant,
) -> None:
    """A reconfigure that keeps MQTT presence on never removes its scripts."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    entry = MagicMock()
    entry.data = {CONF_HOST: "192.0.2.1"}
    entry.options = {CONF_MQTT_PRESENCE: True}
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {"source": "reconfigure"}
    flow._data = {**entry.data, **entry.options}

    with (
        patch.object(flow, "_async_remove_mqtt_presence", AsyncMock()) as remove,
        patch.object(flow, "_get_reconfigure_entry", create=True, return_value=entry),
        patch.object(hass.config_entries, "async_update_entry") as update_entry,
        patch.object(hass.config_entries, "async_reload", AsyncMock()),
    ):
        await flow._create_entry()

    assert update_entry.call_args.kwargs["options"][CONF_MQTT_PRESENCE] is True
    remove.assert_not_awaited()


@pytest.mark.parametrize(
    ("options_flow", "step", "failed", "retry", "back"),
    [
        (
            False,
            "do_deploy_mqtt_presence",
            "deploy_failed",
            "do_deploy_mqtt_presence",
            "mqtt_presence",
        ),
        (
            True,
            "options_do_deploy_mqtt_presence",
            "options_deploy_failed",
            "options_do_deploy_mqtt_presence",
            "options_mqtt_presence",
        ),
        (
            True,
            "options_do_remove_mqtt_presence",
            "options_remove_failed",
            "options_do_remove_mqtt_presence",
            "init",
        ),
        (
            True,
            "options_do_redeploy_user",
            "options_redeploy_user_failed",
            "options_redeploy_user",
            "init",
        ),
    ],
)
async def test_failed_router_change_offers_retry_and_back(
    hass: HomeAssistant, run_step, options_flow, step, failed, retry, back
) -> None:
    """A failed router change shows the error with a Retry and a Back choice."""
    from custom_components.openwrt.config_flow import (
        OpenWrtConfigFlow,
        OpenWrtOptionsFlow,
    )

    if options_flow:
        entry = MagicMock(
            entry_id="e",
            title="router",
            data={CONF_HOST: "192.0.2.1", CONF_USERNAME: "ha", CONF_PASSWORD: "pw"},
            options={},
        )
        flow = OpenWrtOptionsFlow(entry)
        flow._root_credentials = {CONF_USERNAME: "root", CONF_PASSWORD: "pw"}
    else:
        flow = OpenWrtConfigFlow()
        flow.context = {"source": "user"}
        flow._data = {CONF_HOST: "192.0.2.1"}
    flow.hass = hass

    client = AsyncMock()
    client.provision_user.return_value = (False, "boom")
    helpers = "custom_components.openwrt.helpers.mqtt_presence"
    with (
        patch(f"{helpers}.async_deploy_mqtt_presence", return_value=(False, "boom")),
        patch(f"{helpers}.async_remove_mqtt_presence", return_value=(False, "boom")),
        patch(
            "custom_components.openwrt.config_flow.create_client", return_value=client
        ),
    ):
        result = await run_step(flow, getattr(flow, f"async_step_{step}")())

    assert result["type"] == "MENU"
    assert result["step_id"] == failed
    assert result["menu_options"] == [retry, back]
    assert result["description_placeholders"] == {"error": "boom"}
    # Home Assistant needs a step for the menu itself and for each choice,
    # and calls the chosen one with None.
    for step_id in (failed, *result["menu_options"]):
        inspect.signature(getattr(flow, f"async_step_{step_id}")).bind(None)


@pytest.mark.parametrize("source", ["user", "reconfigure"])
async def test_mqtt_step_without_tracking_saves_presence_off(
    hass: HomeAssistant, source: str
) -> None:
    """Without the packages step, Device Tracking off still turns presence off."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow
    from custom_components.openwrt.const import CONF_TRACK_DEVICES

    entry = MagicMock()
    entry.data = {CONF_HOST: "192.0.2.1", CONF_USERNAME: "root"}
    entry.options = {CONF_TRACK_DEVICES: False, CONF_MQTT_PRESENCE: True}
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {"source": source}
    flow._data = {**entry.data, **entry.options}
    flow._packages = None  # The router's packages couldn't be read.
    client = AsyncMock()

    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_remove_mqtt_presence",
            return_value=(True, None),
        ) as remove,
        patch(
            "custom_components.openwrt.config_flow.create_client", return_value=client
        ),
        patch.object(flow, "_get_reconfigure_entry", create=True, return_value=entry),
        patch.object(flow, "async_create_entry") as create_entry,
        patch.object(hass.config_entries, "async_update_entry") as update_entry,
        patch.object(hass.config_entries, "async_reload", AsyncMock()),
    ):
        await flow.async_step_permissions({"acknowledge": True})

    saved = update_entry if source == "reconfigure" else create_entry
    assert saved.call_args.kwargs["options"][CONF_MQTT_PRESENCE] is False
    assert remove.await_count == (source == "reconfigure")


@pytest.mark.parametrize(
    "failure",
    [{"return_value": (False, "rm failed")}, {"side_effect": OSError("refused")}],
)
async def test_reconfigure_saves_nothing_when_removal_fails(
    hass: HomeAssistant, failure: dict
) -> None:
    """A presence the router still runs stays saved, so the user can retry."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    entry = MagicMock()
    entry.data = {CONF_HOST: "192.0.2.1", CONF_USERNAME: "root"}
    entry.options = {CONF_MQTT_PRESENCE: True}
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {"source": "reconfigure"}
    flow._data = {**entry.data, **entry.options}

    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_remove_mqtt_presence",
            **failure,
        ),
        patch(
            "custom_components.openwrt.config_flow.create_client",
            return_value=AsyncMock(),
        ),
        patch.object(flow, "_get_reconfigure_entry", create=True, return_value=entry),
        patch.object(hass.config_entries, "async_update_entry") as update_entry,
        patch.object(hass.config_entries, "async_reload", AsyncMock()),
    ):
        result = await flow.async_step_mqtt_presence({CONF_MQTT_PRESENCE: False})

    assert result["reason"] == "mqtt_remove_failed"
    update_entry.assert_not_called()


async def test_options_without_packages_removes_presence_when_tracking_off(
    hass: HomeAssistant, mock_config_entry
) -> None:
    """Saving options without the packages step still applies the tracking rule."""
    from custom_components.openwrt.config_flow import OpenWrtOptionsFlow
    from custom_components.openwrt.const import CONF_TRACK_DEVICES

    mock_config_entry.options = {CONF_TRACK_DEVICES: False, CONF_MQTT_PRESENCE: True}
    flow = OpenWrtOptionsFlow(mock_config_entry)
    flow.hass = hass
    flow._packages = None

    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_remove_mqtt_presence",
            AsyncMock(return_value=(True, None)),
        ) as remove,
        patch(
            "custom_components.openwrt.config_flow.create_client",
            return_value=AsyncMock(),
        ),
    ):
        result = await flow.async_step_options_permissions({"acknowledge": True})

    assert result["data"][CONF_MQTT_PRESENCE] is False
    remove.assert_awaited_once()
