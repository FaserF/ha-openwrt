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


@pytest.fixture
def flow(hass) -> Iterator[OpenWrtConfigFlow]:
    """A reauth flow for an entry whose stored password stopped working."""
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {"source": provisioning.SOURCE_REAUTH, "entry_id": "entry"}
    entry = MagicMock(entry_id="entry", data=dict(ENTRY_DATA))
    # The test harness's ConfigFlow stand-in lacks these Home Assistant helpers
    with (
        patch.object(
            OpenWrtConfigFlow, "_get_reauth_entry", return_value=entry, create=True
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


async def test_reset_saves_new_password(flow, client) -> None:
    """A reset provisions a new password, shows it and stores it in the entry."""
    await flow.async_step_reauth(dict(ENTRY_DATA))
    with patch.object(flow, "_test_connection", return_value=None) as test:
        result = await flow.async_step_reauth_reset(
            {"username": "root", "password": "root-password"}
        )

        assert test.call_args.args[0]["username"] == "root"
        assert result["step_id"] == "display_new_user"
        new_password = flow._generated_password
        assert client.provision_user.call_args.args == ("homeassistant", new_password)
        assert result["description_placeholders"]["password"] == new_password
        # No "use the new user?" choice: the old password no longer works
        assert result["data_schema"].schema == {}

        result = await flow.async_step_display_new_user({})

    assert test.call_args.args[0]["username"] == "homeassistant"
    assert test.call_args.args[0]["password"] == new_password
    assert result["reason"] == "reauth_successful"
    flow.async_update_reload_and_abort.assert_called_once_with(
        flow._get_reauth_entry.return_value,
        data_updates={"username": "homeassistant", "password": new_password},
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


async def test_reset_provisioning_fails(flow, client) -> None:
    """A failed provisioning leads back to the reset form, not into setup."""
    client.provision_user.return_value = (False, "ANALYSIS: PASSWD_WRITE_FAILED")
    await flow.async_step_reauth(dict(ENTRY_DATA))
    with patch.object(flow, "_test_connection", return_value=None):
        result = await flow.async_step_reauth_reset(
            {"username": "root", "password": "root-password"}
        )
        assert result["step_id"] == "provision_failed"

        result = await flow.async_step_provision_failed({})

    assert result["step_id"] == "reauth_reset"
    flow.async_update_reload_and_abort.assert_not_called()


async def test_reset_new_login_fails(flow, client) -> None:
    """If the new login never works, keep the new password on screen."""
    await flow.async_step_reauth(dict(ENTRY_DATA))
    with patch.object(flow, "_test_connection", return_value=None):
        await flow.async_step_reauth_reset(
            {"username": "root", "password": "root-password"}
        )
    with patch.object(flow, "_test_connection", return_value="invalid_auth"):
        result = await flow.async_step_display_new_user({})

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
