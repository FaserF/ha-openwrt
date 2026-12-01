"""Reconfigure: change the connection without sending stored secrets back."""

from collections.abc import Iterator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import voluptuous as vol

from custom_components.openwrt.config_flow import OpenWrtConfigFlow
from custom_components.openwrt.flows import auth, features

from .test_reauth_reset import OTHER_MAC, ROUTER_MAC, AbortFlow, router_answers

ENTRY_DATA = {
    "host": "192.0.2.1",
    "connection_type": "ubus",
    "username": "homeassistant",
    "password": "stored-password",
    "port": 80,
}
# auto_backup is an option the setup steps do not ask about
ENTRY_OPTIONS = {"track_devices": True, "auto_backup": True}


@pytest.fixture
def flow(hass) -> Iterator[OpenWrtConfigFlow]:
    """A reconfigure flow at the credentials step."""
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {"source": auth.SOURCE_RECONFIGURE, "entry_id": "entry"}
    entry = MagicMock(
        entry_id="entry",
        data=dict(ENTRY_DATA),
        options=dict(ENTRY_OPTIONS),
        unique_id=ROUTER_MAC,
    )

    def abort_if_unique_id_mismatch(reason: str = "unique_id_mismatch") -> None:
        if flow.unique_id != entry.unique_id:
            raise AbortFlow(reason)

    # The test harness's ConfigFlow stand-in lacks these Home Assistant helpers
    with (
        patch.object(
            OpenWrtConfigFlow, "_get_reconfigure_entry", return_value=entry, create=True
        ),
        patch.object(
            OpenWrtConfigFlow,
            "_abort_if_unique_id_mismatch",
            side_effect=abort_if_unique_id_mismatch,
            create=True,
        ),
        patch.object(
            OpenWrtConfigFlow,
            "async_update_reload_and_abort",
            return_value={"type": "ABORT", "reason": "reconfigure_successful"},
            create=True,
        ),
        patch.object(flow, "async_step_permissions", return_value="permissions"),
    ):
        yield flow


async def credentials_form(flow: OpenWrtConfigFlow) -> dict:
    await flow.async_step_reconfigure()
    return await flow.async_step_manual_entry(
        {"host": "192.0.2.1", "connection_type": "ubus"}
    )


async def test_stored_password_not_sent(flow) -> None:
    """The form leaves the password empty, and empty keeps the stored one."""
    result = await credentials_form(flow)
    password = next(k for k in result["data_schema"].schema if k == "password")
    assert password.default is vol.UNDEFINED

    with router_answers(flow) as test:
        result = await flow.async_step_credentials(
            {"username": "homeassistant", "password": "", "use_ssl": False}
        )

    assert result == "permissions"
    assert test.call_args.args[0]["password"] == "stored-password"


async def test_new_password_saved(flow) -> None:
    """A new password is tested and saved; unasked options stay options."""
    await credentials_form(flow)
    with router_answers(flow) as test:
        await flow.async_step_credentials(
            {"username": "homeassistant", "password": "new-password", "use_ssl": False}
        )
    assert test.call_args.args[0]["password"] == "new-password"

    result = await flow._create_entry()

    assert result["reason"] == "reconfigure_successful"
    flow.async_update_reload_and_abort.assert_called_once_with(
        flow._get_reconfigure_entry.return_value,
        data_updates={**ENTRY_DATA, "password": "new-password", "use_ssl": False},
        options=ENTRY_OPTIONS,
    )


async def test_other_router_aborts(flow) -> None:
    """Pointing the entry at a different router stops before saving."""
    await credentials_form(flow)
    with (
        router_answers(flow, mac=OTHER_MAC),
        pytest.raises(AbortFlow, match="wrong_router"),
    ):
        await flow.async_step_credentials(
            {"username": "homeassistant", "password": "", "use_ssl": False}
        )
    flow.async_update_reload_and_abort.assert_not_called()


@pytest.mark.parametrize(
    ("typed_password", "expected"),
    [
        # Both fields left empty: keep the stored login
        ("", {"password": "stored-password", "ssh_key": "stored-key"}),
        # The SSH client ignores the password while a key is set
        ("new-password", {"password": "new-password", "ssh_key": ""}),
    ],
)
async def test_ssh_secrets(flow, typed_password, expected) -> None:
    """A new password alone switches an SSH entry from its key to the password."""
    entry = flow._get_reconfigure_entry.return_value
    entry.data = {**ENTRY_DATA, "connection_type": "ssh", "ssh_key": "stored-key"}
    await flow.async_step_reconfigure()
    await flow.async_step_manual_entry({"host": "192.0.2.1", "connection_type": "ssh"})
    with router_answers(flow) as test:
        await flow.async_step_ssh(
            {
                "username": "homeassistant",
                "password": typed_password,
                "ssh_key": "",
                "port": 22,
            }
        )

    sent = test.call_args.args[0]
    assert {k: sent[k] for k in expected} == expected


SENSOR_TOGGLES = ["enable_nlbwmon_sensors", "enable_snort_sensors"]


def read_toggle(options: dict, data: dict, key: str) -> bool:
    """Read a sensor toggle the way setup, the sensors and the coordinator do."""
    return options.get(key, data.get(key, False))


@pytest.mark.parametrize("key", SENSOR_TOGGLES)
async def test_sensor_toggle_saved_over_options(flow, key) -> None:
    """A sensor toggle changed in reconfigure wins over the one saved in Options."""
    entry = flow._get_reconfigure_entry.return_value
    entry.options = {**ENTRY_OPTIONS, key: True}
    await credentials_form(flow)
    flow._data[key] = False

    await flow._create_entry()

    saved = flow.async_update_reload_and_abort.call_args.kwargs
    assert key not in saved["data_updates"]
    data = {**entry.data, **saved["data_updates"]}
    assert read_toggle(saved["options"], data, key) is False


@pytest.mark.parametrize("key", SENSOR_TOGGLES)
async def test_new_entry_sensor_toggle_is_read(hass, key) -> None:
    """A new entry keeps the toggle in options, where every reader looks first."""
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {"source": "user"}
    flow._data = {**ENTRY_DATA, key: True}

    with patch.object(flow, "async_create_entry") as create:
        await flow._create_entry()

    saved = create.call_args.kwargs
    assert read_toggle(saved["options"], saved["data"], key) is True


def form_defaults(result: dict) -> dict:
    return {
        key.schema: key.default()
        for key in result["data_schema"].schema
        if key.default is not vol.UNDEFINED
    }


async def packages_form(flow: OpenWrtConfigFlow, **packages: bool) -> dict:
    # Every package installed unless given, so a saved "off" differs from the
    # setup default
    flow._packages = MagicMock(**packages)
    with (
        patch.object(
            features.translation, "async_get_translations", AsyncMock(return_value={})
        ),
        patch.object(features, "_generate_package_table", return_value=""),
    ):
        return await flow.async_step_packages()


async def test_packages_step_shows_saved_toggles(flow) -> None:
    """Reconfigure starts from the saved toggles, options over data."""
    entry = flow._get_reconfigure_entry.return_value
    entry.data = {**ENTRY_DATA, "enable_led": False, "enable_vpn": True}
    entry.options = {
        **ENTRY_OPTIONS,
        "track_devices": False,
        "enable_vpn": False,
        "enable_nlbwmon_sensors": False,
    }
    await flow.async_step_reconfigure()

    defaults = form_defaults(await packages_form(flow))

    assert defaults["track_devices"] is False
    assert defaults["enable_led"] is False
    assert defaults["enable_vpn"] is False
    assert defaults["enable_nlbwmon_sensors"] is False
    assert defaults["enable_load"] is True


async def test_packages_step_turns_off_features_whose_package_is_gone(
    flow,
) -> None:
    """A saved "on" for a package that is no longer installed starts off."""
    entry = flow._get_reconfigure_entry.return_value
    entry.options = {**ENTRY_OPTIONS, "enable_sqm": True, "enable_snort_sensors": True}
    await flow.async_step_reconfigure()

    defaults = form_defaults(await packages_form(flow, sqm_scripts=False))

    assert defaults["enable_sqm"] is False
    assert defaults["enable_snort_sensors"] is True


async def test_new_entry_packages_step_defaults(hass) -> None:
    """Setup still starts from what is installed."""
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {"source": "user"}
    flow._data = dict(ENTRY_DATA)

    defaults = form_defaults(await packages_form(flow))

    assert all(defaults.values())


MQTT_OPTIONS = {
    "mqtt_presence": True,
    "mqtt_broker": "192.0.2.10",
    "mqtt_port": 1884,
    "mqtt_username": "router",
    "mqtt_password": "stored-mqtt-password",
}


async def mqtt_form(flow: OpenWrtConfigFlow) -> dict:
    entry = flow._get_reconfigure_entry.return_value
    entry.options = {**ENTRY_OPTIONS, **MQTT_OPTIONS}
    await flow.async_step_reconfigure()
    flow._permissions = MagicMock(write_mqtt=True)
    return await flow.async_step_mqtt_presence()


async def test_mqtt_step_shows_saved_values_but_not_the_password(flow) -> None:
    """The saved MQTT settings are pre-filled, and empty keeps the password."""
    result = await mqtt_form(flow)
    password = next(k for k in result["data_schema"].schema if k == "mqtt_password")
    assert password.default is vol.UNDEFINED
    defaults = form_defaults(result)
    assert defaults == {k: v for k, v in MQTT_OPTIONS.items() if k != "mqtt_password"}

    # The frontend leaves out a field the user left empty
    with patch.object(flow, "async_step_mqtt_zone", return_value="zone"):
        assert await flow.async_step_mqtt_presence(defaults) == "zone"
        assert flow._data["mqtt_password"] == "stored-mqtt-password"
        await flow.async_step_mqtt_presence({**defaults, "mqtt_password": ""})
        assert flow._data["mqtt_password"] == "stored-mqtt-password"
        await flow.async_step_mqtt_presence({**defaults, "mqtt_password": "new"})
        assert flow._data["mqtt_password"] == "new"


@pytest.mark.parametrize("removed", [True, False])
async def test_mqtt_switched_off_is_removed_and_saved(flow, removed) -> None:
    """Switching MQTT presence off removes it from the router before saving."""
    await mqtt_form(flow)
    with (
        patch.object(features, "create_client") as create_client,
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_remove_mqtt_presence",
            return_value=(removed, None if removed else "boom"),
        ) as remove,
    ):
        create_client.return_value.connect = AsyncMock()
        create_client.return_value.disconnect = AsyncMock()
        result = await flow.async_step_mqtt_presence({"mqtt_presence": False})

    remove.assert_called_once()
    if removed:
        assert result["reason"] == "reconfigure_successful"
        saved = flow.async_update_reload_and_abort.call_args.kwargs["options"]
        assert saved["mqtt_presence"] is False
    else:
        assert result["errors"] == {"base": "mqtt_remove_failed"}
        flow.async_update_reload_and_abort.assert_not_called()


@pytest.mark.parametrize("source", ["user", "reconfigure"])
async def test_mqtt_off_removes_nothing_that_was_not_on(flow, source) -> None:
    """Off in setup, or off before and after, leaves the router alone."""
    entry = flow._get_reconfigure_entry.return_value
    entry.options = {**ENTRY_OPTIONS, **MQTT_OPTIONS, "mqtt_presence": False}
    await flow.async_step_reconfigure()
    flow.context = {"source": source}
    with (
        patch.object(features, "create_client") as create_client,
        patch.object(flow, "_create_entry", return_value="saved"),
    ):
        assert await flow.async_step_mqtt_presence({"mqtt_presence": False}) == "saved"
    create_client.assert_not_called()


async def test_mqtt_left_on_after_a_failed_removal_is_deployed(flow) -> None:
    """A removal that failed part way is undone by deploying again."""
    defaults = form_defaults(await mqtt_form(flow))
    entry = flow._get_reconfigure_entry.return_value
    entry.options["mqtt_zone"] = "zone.home"
    with (
        patch.object(features, "create_client") as create_client,
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_remove_mqtt_presence",
            return_value=(False, "boom"),
        ),
    ):
        create_client.return_value.connect = AsyncMock()
        create_client.return_value.disconnect = AsyncMock()
        await flow.async_step_mqtt_presence({"mqtt_presence": False})
    await flow.async_step_mqtt_presence(defaults)
    with patch.object(
        flow, "async_step_do_deploy_mqtt_presence", return_value="deploy"
    ):
        result = await flow.async_step_mqtt_zone({"mqtt_zone": "zone.home"})

    assert result == "deploy"


@pytest.mark.parametrize(
    ("change", "deployed"),
    [
        ({}, False),
        ({"mqtt_broker": "192.0.2.11"}, True),
        ({"mqtt_password": "new"}, True),
    ],
)
async def test_mqtt_left_on_is_deployed_only_when_changed(
    flow, change, deployed
) -> None:
    """Reconfigure deploys MQTT presence again only if its settings changed."""
    defaults = form_defaults(await mqtt_form(flow))
    entry = flow._get_reconfigure_entry.return_value
    entry.options["mqtt_zone"] = "zone.home"
    await flow.async_step_mqtt_presence({**defaults, **change})
    with (
        patch.object(flow, "async_step_do_deploy_mqtt_presence", return_value="deploy"),
        patch.object(flow, "_create_entry", return_value="saved"),
    ):
        result = await flow.async_step_mqtt_zone({"mqtt_zone": "zone.home"})

    assert result == ("deploy" if deployed else "saved")
