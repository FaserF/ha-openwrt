# mypy: disable-error-code="attr-defined,has-type,assignment"
"""User-facing provisioning form and credential confirmation steps."""

from __future__ import annotations

import logging
from functools import partial
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    SOURCE_REAUTH,
    SOURCE_RECONFIGURE,
    ConfigFlowResult,
)
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME

from .helpers import selector
from .progress import NextStep

_LOGGER = logging.getLogger(__name__)


class ProvisioningStepsMixin:
    """Provisioning menu, reuse, failure tip, and new-user display steps."""

    async def async_step_provision_user(
        self,
        user_input: dict[str, Any] | None = None,
        errors: dict[str, str] | None = None,
    ) -> ConfigFlowResult:
        """Step to ask if user wants to provision a dedicated user."""
        _LOGGER.info(
            "Entering async_step_provision_user: input=%s, errors=%s",
            user_input,
            errors,
        )
        if user_input is not None:
            mode = user_input.get("mode")
            if mode in {"create", "reset"}:
                return await self.async_step_do_provision()
            if mode == "reuse":
                return await self.async_step_reuse_user()
            return await self.async_step_permissions()

        options = ["create", "skip"]
        default_mode = "create"
        user_exists_info = ""

        if self._homeassistant_user_exists:
            options = ["reuse", "reset", "skip"]
            default_mode = "reuse"
            user_exists_info = "An existing **homeassistant** user was detected on your router. You can either reuse it or reset it with a new password and freshly generated permissions."
        if self.source == SOURCE_RECONFIGURE:
            default_mode = "skip"

        return self.async_show_form(
            step_id="provision_user",
            data_schema=vol.Schema(
                {
                    vol.Required("mode", default=default_mode): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=options,
                            translation_key="provision_mode",
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        ),
                    ),
                },
            ),
            errors=errors or {},
            description_placeholders={
                "security_link": "https://github.com/FaserF/ha-openwrt/blob/main/SECURITY.md",
                "user_exists_info": user_exists_info,
            },
        )

    async def async_step_reuse_user(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Step to ask for existing user password."""
        errors: dict[str, str] = {}
        if user_input is not None:
            test_data = self._data.copy()
            test_data[CONF_USERNAME] = "homeassistant"
            test_data[CONF_PASSWORD] = user_input[CONF_PASSWORD]

            error = await self._test_connection(test_data)
            if not error:
                self._data.update(test_data)
                return await self.async_step_permissions()
            errors["base"] = error

        return self.async_show_form(
            step_id="reuse_user",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): str}),
            errors=errors,
        )

    def _analyze_provision_error(self, error_text: str) -> str:
        """Analyze the provisioning error and return a user-friendly tip."""
        if "ANALYSIS: PASSWD_WRITE_FAILED" in error_text:
            return "The router's /etc/passwd file is read-only or the disk is full. This is common on some specialized firmwares or if the Overlay partition is not mounted."
        if (
            "ANALYSIS: CHPASSWD_FAILED" in error_text
            or "ANALYSIS: PASSWD_BINARY_FAILED" in error_text
        ):
            return "The password update failed. This can happen if the router uses a specialized authentication backend or if the password contains unsupported characters."
        if "ANALYSIS: ACL_WRITE_FAILED" in error_text:
            return "Could not create the ACL file at /usr/share/rpcd/acl.d/. This usually means the partition is read-only (standard for SquashFS builds without an Overlay)."
        if "ANALYSIS: UCI_COMMIT_FAILED" in error_text:
            return "Failed to save configuration changes via UCI. Check if another process is locking the UCI database."
        if not error_text or error_text.strip() == "":
            return "The router returned an empty response. This often means the 'file.exec' command was blocked by the router's security policy (common on Xiaomi/OEM firmwares)."
        if "permission denied" in error_text.lower():
            return "Permission denied. Ensure you are connecting as 'root' or that your current user has 'file.exec' permissions."

        return "An unexpected error occurred during execution. See the logs below for details."

    async def async_step_provision_failed(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Handle provisioning failure step."""
        if user_input is not None:
            if self.source == SOURCE_REAUTH:
                return await self.async_step_reauth_reset()
            return await self.async_step_permissions()

        tip = self._analyze_provision_error(self._provision_error or "")
        return self.async_show_form(
            step_id="provision_failed",
            errors={"base": "provision_failed"},
            description_placeholders={
                "error": self._provision_error or "Unknown error",
                "tip": tip,
            },
        )

    async def async_step_display_new_user(
        self,
        user_input: dict[str, Any] | None = None,
        errors: dict[str, str] | None = None,
    ) -> ConfigFlowResult:
        """Display the new user credentials and ask to use them."""
        reauth = self.source == SOURCE_REAUTH
        if user_input is not None:
            if not (reauth or user_input.get("use_new_user")):
                return await self.async_step_permissions()

            self._data[CONF_USERNAME] = "homeassistant"
            self._data[CONF_PASSWORD] = self._generated_password
            return await self.async_step_wait_new_user()

        return self.async_show_form(
            step_id="display_new_user",
            data_schema=vol.Schema(
                {} if reauth else {vol.Required("use_new_user", default=True): bool}
            ),
            errors=errors or {},
            description_placeholders={
                "username": "homeassistant",
                "password": self._generated_password or "",
            },
        )

    async def async_step_wait_new_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Wait for the router to accept the new login while showing progress."""
        return await self._async_progress("wait_new_user", self._async_check_new_user)

    async def _async_check_new_user(self) -> NextStep:
        """Log in as the new user and pick the step that follows."""
        reauth = self.source == SOURCE_REAUTH
        error = await self._async_wait_for_new_user()
        if error is None:
            if reauth:
                return lambda: self.async_update_reload_and_abort(
                    self._get_reauth_entry(), data=self._data
                )
            return self.async_step_permissions
        if not reauth:
            return partial(self.async_step_provision_user, errors={"base": error})
        return partial(self.async_step_display_new_user, errors={"base": error})
