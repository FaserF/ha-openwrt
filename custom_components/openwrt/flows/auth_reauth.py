# mypy: disable-error-code="attr-defined,has-type,assignment"
"""Reauthentication steps for OpenWrt config flow."""

from __future__ import annotations

import re
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import SOURCE_RECONFIGURE, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.helpers import device_registry as dr

from ..const import (
    CONF_API_TOKEN,
    CONF_CONNECTION_TYPE,
    CONF_SSH_KEY,
    CONNECTION_TYPE_UAPI,
    DEFAULT_USERNAME,
)

# A unique ID in the form dr.format_mac() returns
_MAC_UNIQUE_ID = re.compile(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}")


class AuthReauthMixin:
    """Reauthentication and router identity verification steps."""

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        """Handle re-authentication."""
        self._data = dict(entry_data)
        return await self.async_step_reauth_method()

    async def async_step_reauth_method(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Ask whether the user knows the new password or wants a reset."""
        return self.async_show_menu(
            step_id="reauth_method",
            menu_options=["reauth_confirm", "reauth_reset"],
            description_placeholders={"host": self._data.get(CONF_HOST, "")},
        )

    async def async_step_reauth_reset(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Reset the homeassistant account with root credentials."""
        errors: dict[str, str] = {}
        if user_input is not None:
            root_data = self._reauth_data(user_input)
            error = await self._test_connection(root_data)
            if not error:
                await self._async_abort_if_other_router()
                self._data = root_data
                return await self.async_step_do_provision()
            errors["base"] = error

        return self.async_show_form(
            step_id="reauth_reset",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_USERNAME, default="root"): str,
                    vol.Required(CONF_PASSWORD): str,
                }
            ),
            errors=errors,
            description_placeholders={"host": self._data.get(CONF_HOST, "")},
        )

    async def async_step_reauth_confirm(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Log in with the new password and save it in the config entry."""
        errors: dict[str, str] = {}

        if user_input is not None:
            self._data = self._reauth_data(user_input)
            error = await self._test_connection(self._data)
            if not error:
                await self._async_abort_if_other_router()
                return self.async_update_reload_and_abort(
                    self._get_reauth_entry(), data=self._data
                )
            errors["base"] = error

        if self._data.get(CONF_CONNECTION_TYPE) == CONNECTION_TYPE_UAPI:
            schema = vol.Schema(
                {
                    vol.Required(CONF_API_TOKEN): str,
                },
            )
        else:
            schema = vol.Schema(
                {
                    vol.Required(
                        CONF_USERNAME,
                        default=self._data.get(CONF_USERNAME, DEFAULT_USERNAME),
                    ): str,
                    vol.Required(CONF_PASSWORD): str,
                },
            )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=schema,
            errors=errors,
        )

    def _reauth_data(self, user_input: dict[str, Any]) -> dict[str, Any]:
        """Return the entry data with the submitted login and no SSH key."""
        data = {**self._get_reauth_entry().data, **user_input}
        data.pop(CONF_SSH_KEY, None)
        return data

    async def _async_abort_if_other_router(self) -> None:
        """Abort a reauth or reconfigure if another router answers at the host."""
        if self.source == SOURCE_RECONFIGURE:
            entry, reason = self._get_reconfigure_entry(), "wrong_router"
        else:
            entry, reason = self._get_reauth_entry(), "unique_id_mismatch"
        mac = self._device_info.get("mac_address")
        if mac and _MAC_UNIQUE_ID.fullmatch(entry.unique_id or ""):
            await self.async_set_unique_id(dr.format_mac(mac))
            self._abort_if_unique_id_mismatch(reason=reason)
