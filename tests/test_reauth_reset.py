"""Reauthentication: reset the homeassistant account with root credentials."""

from collections.abc import Iterator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.openwrt.config_flow import OpenWrtConfigFlow
from custom_components.openwrt.flows import provisioning

ENTRY_DATA = {
    "host": "192.0.2.1",
    "connection_type": "ubus",
    "username": "homeassistant",
    "password": "stale-password",
}
# Locally administered MAC addresses, which scripts/check_private_data.py allows
ROUTER_MAC = "02:00:00:00:00:01"
OTHER_MAC = "02:00:00:00:00:02"


class AbortFlow(Exception):
    """Stands in for Home Assistant's AbortFlow, which the harness mocks."""


@pytest.fixture
def flow(hass) -> Iterator[OpenWrtConfigFlow]:
    """A reauth flow for an entry whose stored password stopped working."""
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    hass.config_entries.async_reload = AsyncMock()
    flow.context = {"source": provisioning.SOURCE_REAUTH, "entry_id": "entry"}
    entry = MagicMock(entry_id="entry", data=dict(ENTRY_DATA), unique_id=ROUTER_MAC)

    def abort_if_unique_id_mismatch(reason: str = "unique_id_mismatch") -> None:
        # Home Assistant's check, for a reauth flow
        if flow.unique_id != entry.unique_id:
            raise AbortFlow(reason)

    # The test harness's ConfigFlow stand-in lacks these Home Assistant helpers
    with (
        patch.object(
            OpenWrtConfigFlow, "_get_reauth_entry", return_value=entry, create=True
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
            return_value={"type": "ABORT", "reason": "reauth_successful"},
            create=True,
        ),
        patch.object(
            OpenWrtConfigFlow,
            "async_show_menu",
            side_effect=lambda **kw: {"type": "MENU", **kw},
            create=True,
        ),
    ):
        yield flow


@pytest.fixture
def client() -> Iterator[AsyncMock]:
    """A router client whose provisioning succeeds."""
    client = AsyncMock()
    client.provision_user.return_value = (True, None)
    with (
        patch(
            "custom_components.openwrt.config_flow.create_client",
            return_value=client,
        ),
        patch("custom_components.openwrt.flows.provisioning.asyncio.sleep"),
    ):
        yield client


async def test_reauth_offers_reset(flow) -> None:
    """Reauthentication lets the user pick between a password and a reset."""
    result = await flow.async_step_reauth(dict(ENTRY_DATA))

    assert result["type"] == "MENU"
    assert result["step_id"] == "reauth_method"
    assert result["menu_options"] == ["reauth_confirm", "reauth_reset"]
    # The frontend reloads the shown step without input; the reauth entry step
    # itself requires the entry data, so the menu must be its own step
    assert (await flow.async_step_reauth_method())["step_id"] == "reauth_method"


async def test_reset_saves_new_password(flow, client, run_step) -> None:
    """A reset provisions a new password, shows it and stores it in the entry."""
    await flow.async_step_reauth(dict(ENTRY_DATA))
    with patch.object(flow, "_test_connection", return_value=None) as test:
        result = await run_step(
            flow,
            flow.async_step_reauth_reset(
                {"username": "root", "password": "root-password"}
            ),
        )

        assert test.call_args.args[0]["username"] == "root"
        assert result["step_id"] == "display_new_user"
        new_password = flow._generated_password
        assert client.provision_user.call_args.args == ("homeassistant", new_password)
        assert result["description_placeholders"]["password"] == new_password
        # No "use the new user?" choice: the old password no longer works
        assert result["data_schema"].schema == {}

        result = await run_step(flow, flow.async_step_display_new_user({}))

    assert test.call_args.args[0]["username"] == "homeassistant"
    assert test.call_args.args[0]["password"] == new_password
    assert result["reason"] == "reauth_successful"
    flow.async_update_reload_and_abort.assert_called_once_with(
        flow._get_reauth_entry.return_value,
        data={**ENTRY_DATA, "password": new_password},
    )


async def test_reset_wrong_root_password(flow, client) -> None:
    """A wrong root password stays on the form and touches nothing."""
    await flow.async_step_reauth(dict(ENTRY_DATA))
    with patch.object(flow, "_test_connection", return_value="invalid_auth"):
        result = await flow.async_step_reauth_reset(
            {"username": "root", "password": "wrong"}
        )

    assert result["step_id"] == "reauth_reset"
    assert result["errors"] == {"base": "invalid_auth"}
    client.provision_user.assert_not_called()


async def test_reset_provisioning_fails(flow, client, run_step) -> None:
    """A failed provisioning leads back to the reset form, not into setup."""
    client.provision_user.return_value = (False, "ANALYSIS: PASSWD_WRITE_FAILED")
    await flow.async_step_reauth(dict(ENTRY_DATA))
    with patch.object(flow, "_test_connection", return_value=None):
        result = await run_step(
            flow,
            flow.async_step_reauth_reset(
                {"username": "root", "password": "root-password"}
            ),
        )
        assert result["step_id"] == "provision_failed"

        result = await flow.async_step_provision_failed({})

    assert result["step_id"] == "reauth_reset"
    flow.async_update_reload_and_abort.assert_not_called()


async def test_reset_new_login_fails(flow, client, run_step) -> None:
    """If the new login never works, keep the new password on screen."""
    await flow.async_step_reauth(dict(ENTRY_DATA))
    with patch.object(flow, "_test_connection", return_value=None):
        await run_step(
            flow,
            flow.async_step_reauth_reset(
                {"username": "root", "password": "root-password"}
            ),
        )
    with patch.object(flow, "_test_connection", return_value="invalid_auth"):
        result = await run_step(flow, flow.async_step_display_new_user({}))

    assert result["step_id"] == "display_new_user"
    assert result["errors"] == {"base": "invalid_auth"}
    assert result["description_placeholders"]["password"] == flow._generated_password
    flow.async_update_reload_and_abort.assert_not_called()


async def test_setup_flow_still_asks_to_switch(hass, client) -> None:
    """Outside reauthentication, the user still chooses whether to switch."""
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow._data = {**ENTRY_DATA, "username": "root", "password": "root-password"}
    flow._generated_password = "generated"

    result = await flow.async_step_display_new_user()
    assert "use_new_user" in result["data_schema"].schema

    with patch.object(flow, "async_step_permissions", return_value="permissions"):
        assert await flow.async_step_display_new_user({"use_new_user": False}) == (
            "permissions"
        )
    assert flow._data["username"] == "root"


def router_answers(flow, mac: str | None = ROUTER_MAC, error: str | None = None):
    """Patch the connection test: it reads the MAC address of the router."""

    async def test_connection(data):
        flow._device_info = {"mac_address": mac}
        return error

    return patch.object(flow, "_test_connection", side_effect=test_connection)


async def test_confirm_saves_password(flow) -> None:
    """The new password is checked, saved and the entry reloaded in one go."""
    await flow.async_step_reauth(dict(ENTRY_DATA))
    with router_answers(flow) as test:
        result = await flow.async_step_reauth_confirm(
            {"username": "homeassistant", "password": "new-password"}
        )

    assert test.call_args.args[0]["password"] == "new-password"
    assert result["reason"] == "reauth_successful"
    flow.async_update_reload_and_abort.assert_called_once_with(
        flow._get_reauth_entry.return_value,
        data={**ENTRY_DATA, "password": "new-password"},
    )
    flow.hass.config_entries.async_update_entry.assert_not_called()


async def test_confirm_error_stays_on_form(flow) -> None:
    """A failed login stays on the form, even with a diagnostic report.

    The diagnostics step leads into the setup steps, which in a reauth flow end
    in "already configured" instead of saving the password.
    """
    await flow.async_step_reauth(dict(ENTRY_DATA))

    async def test_connection(data):
        flow._diagnostic_report = "report"
        return "cannot_connect"

    with patch.object(flow, "_test_connection", side_effect=test_connection):
        result = await flow.async_step_reauth_confirm(
            {"username": "homeassistant", "password": "new-password"}
        )

    assert result["step_id"] == "reauth_confirm"
    assert result["errors"] == {"base": "cannot_connect"}
    flow.async_update_reload_and_abort.assert_not_called()


async def test_confirm_other_router(flow) -> None:
    """A different router at the stored host does not get the entry."""
    await flow.async_step_reauth(dict(ENTRY_DATA))
    with router_answers(flow, OTHER_MAC), pytest.raises(AbortFlow, match="mismatch"):
        await flow.async_step_reauth_confirm(
            {"username": "homeassistant", "password": "new-password"}
        )

    flow.async_update_reload_and_abort.assert_not_called()


async def test_reset_other_router(flow, client) -> None:
    """A different router at the stored host gets no homeassistant account."""
    await flow.async_step_reauth(dict(ENTRY_DATA))
    with router_answers(flow, OTHER_MAC), pytest.raises(AbortFlow, match="mismatch"):
        await flow.async_step_reauth_reset({"username": "root", "password": "root"})

    client.provision_user.assert_not_called()


@pytest.mark.parametrize(
    ("unique_id", "mac"),
    [
        # Set up when the router reported no MAC address: the host is the
        # unique ID until the coordinator reads a MAC
        ("192.0.2.1", ROUTER_MAC),
        # An entry without unique ID
        (None, ROUTER_MAC),
        # The router reports no MAC address now
        (ROUTER_MAC, None),
    ],
)
async def test_unknown_identity_is_not_locked_out(flow, unique_id, mac) -> None:
    """Entries that cannot be compared by MAC address can still reauthenticate."""
    flow._get_reauth_entry.return_value.unique_id = unique_id
    await flow.async_step_reauth(dict(ENTRY_DATA))
    with router_answers(flow, mac):
        result = await flow.async_step_reauth_confirm(
            {"username": "homeassistant", "password": "new-password"}
        )

    assert result["reason"] == "reauth_successful"


SSH_ENTRY_DATA = {
    **ENTRY_DATA,
    "connection_type": "ssh",
    "port": 22,
    "ssh_key": "-----BEGIN OPENSSH PRIVATE KEY-----",
}


async def test_reset_ssh_logs_in_with_passwords(flow, client, run_step) -> None:
    """With a stored SSH key, the reset still checks the typed root password.

    The SSH client uses the key whenever there is one and ignores the password.
    """
    flow._get_reauth_entry.return_value.data = dict(SSH_ENTRY_DATA)
    await flow.async_step_reauth(dict(SSH_ENTRY_DATA))
    with router_answers(flow) as test:
        await run_step(
            flow, flow.async_step_reauth_reset({"username": "root", "password": "root"})
        )
        root_login = dict(test.call_args.args[0])
        result = await run_step(flow, flow.async_step_display_new_user({}))
        new_login = test.call_args.args[0]

    assert "ssh_key" not in root_login
    assert root_login["password"] == "root"
    assert "ssh_key" not in new_login
    assert new_login["password"] == flow._generated_password
    assert result["reason"] == "reauth_successful"
    # From now on the entry logs in with the new password
    saved = flow.async_update_reload_and_abort.call_args.kwargs["data"]
    assert saved == {
        "host": "192.0.2.1",
        "connection_type": "ssh",
        "port": 22,
        "username": "homeassistant",
        "password": flow._generated_password,
    }


async def test_confirm_ssh_logs_in_with_password(flow) -> None:
    """With a stored SSH key, the typed password is what gets checked and saved."""
    flow._get_reauth_entry.return_value.data = dict(SSH_ENTRY_DATA)
    await flow.async_step_reauth(dict(SSH_ENTRY_DATA))
    with router_answers(flow) as test:
        await flow.async_step_reauth_confirm(
            {"username": "homeassistant", "password": "new-password"}
        )

    assert "ssh_key" not in test.call_args.args[0]
    assert "ssh_key" not in flow.async_update_reload_and_abort.call_args.kwargs["data"]
