"""Reconfigure: change the connection without sending stored secrets back."""

from collections.abc import Iterator
from unittest.mock import MagicMock, patch

import pytest
import voluptuous as vol

from custom_components.openwrt.config_flow import OpenWrtConfigFlow
from custom_components.openwrt.flows import auth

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


async def test_stored_password_not_sent(flow, run_step) -> None:
    """The form leaves the password empty, and empty keeps the stored one."""
    result = await credentials_form(flow)
    password = next(k for k in result["data_schema"].schema if k == "password")
    assert password.default is vol.UNDEFINED

    with router_answers(flow) as test:
        result = await run_step(
            flow,
            flow.async_step_credentials(
                {"username": "homeassistant", "password": "", "use_ssl": False}
            ),
        )

    assert result == "permissions"
    assert test.call_args.args[0]["password"] == "stored-password"


async def test_new_password_saved(flow, run_step) -> None:
    """A new password is tested and saved; unasked options stay options."""
    await credentials_form(flow)
    with router_answers(flow) as test:
        await run_step(
            flow,
            flow.async_step_credentials(
                {
                    "username": "homeassistant",
                    "password": "new-password",
                    "use_ssl": False,
                }
            ),
        )
    assert test.call_args.args[0]["password"] == "new-password"

    result = await flow._create_entry()

    assert result["reason"] == "reconfigure_successful"
    flow.async_update_reload_and_abort.assert_called_once_with(
        flow._get_reconfigure_entry.return_value,
        data_updates={**ENTRY_DATA, "password": "new-password", "use_ssl": False},
        options=ENTRY_OPTIONS,
    )


async def test_other_router_aborts(flow, run_step) -> None:
    """Pointing the entry at a different router stops before saving."""
    await credentials_form(flow)
    with (
        router_answers(flow, mac=OTHER_MAC),
        pytest.raises(AbortFlow, match="wrong_router"),
    ):
        await run_step(
            flow,
            flow.async_step_credentials(
                {"username": "homeassistant", "password": "", "use_ssl": False}
            ),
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
async def test_ssh_secrets(flow, run_step, typed_password, expected) -> None:
    """A new password alone switches an SSH entry from its key to the password."""
    entry = flow._get_reconfigure_entry.return_value
    entry.data = {**ENTRY_DATA, "connection_type": "ssh", "ssh_key": "stored-key"}
    await flow.async_step_reconfigure()
    await flow.async_step_manual_entry({"host": "192.0.2.1", "connection_type": "ssh"})
    with router_answers(flow) as test:
        await run_step(
            flow,
            flow.async_step_ssh(
                {
                    "username": "homeassistant",
                    "password": typed_password,
                    "ssh_key": "",
                    "port": 22,
                }
            ),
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
