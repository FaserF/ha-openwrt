# mypy: disable-error-code="attr-defined,has-type,assignment"
from __future__ import annotations

import asyncio
import contextlib
import logging
from functools import partial
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigFlowResult,
)
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME
from homeassistant.helpers.redact import async_redact_data

from ..api.base import DiagnosticResult
from ..const import (
    CONF_API_TOKEN,
    CONF_CONNECTION_TYPE,
    CONF_DHCP_SOFTWARE,
    CONF_SSH_KEY,
    CONF_UAPI_PATH,
    CONF_UBUS_PATH,
    CONF_USE_SSL,
    CONF_VERIFY_SSL,
    CONNECTION_TYPE_MAP,
    CONNECTION_TYPE_UAPI,
    CONNECTION_TYPE_UBUS,
    DEFAULT_PORT_SSH,
    DEFAULT_PORT_UAPI,
    DEFAULT_PORT_UAPI_HTTP,
    DEFAULT_PORT_UBUS,
    DEFAULT_PORT_UBUS_SSL,
    DEFAULT_UAPI_PATH,
    DEFAULT_UBUS_PATH,
    DEFAULT_USE_SSL,
    DEFAULT_USERNAME,
    DEFAULT_VERIFY_SSL,
    DOMAIN,
    SECRET_KEYS,
)
from .auth_errors import AUTH_ERRORS, map_test_error
from .auth_probe import AuthProbeMixin
from .auth_reauth import AuthReauthMixin
from .helpers import _generate_diagnostic_report, selector, translation
from .progress import NextStep


def async_get_clientsession(*args: Any, **kwargs: Any) -> Any:
    from .. import config_flow

    return config_flow.async_get_clientsession(*args, **kwargs)


def create_client(*args: Any, **kwargs: Any) -> Any:
    from .. import config_flow

    return config_flow.create_client(*args, **kwargs)


_LOGGER = logging.getLogger(__name__)

# Seconds the diagnostics after a failed connection test may take.
DIAGNOSTICS_TIMEOUT = 15


class AuthFlowMixin(AuthProbeMixin, AuthReauthMixin):
    """Credentials, SSH, reauthentication, and connection test steps."""

    async def async_step_credentials(
        self,
        user_input: dict[str, Any] | None = None,
        errors: dict[str, str] | None = None,
    ) -> ConfigFlowResult:
        """Handle credentials step for ubus/LuCI RPC."""
        if user_input is not None:
            self._data.update(self._keep_stored_secrets(user_input))

            if not user_input.get(CONF_PORT):
                if self._data.get(CONF_CONNECTION_TYPE) == CONNECTION_TYPE_UAPI:
                    self._data[CONF_PORT] = (
                        DEFAULT_PORT_UAPI
                        if self._data.get(CONF_USE_SSL, True)
                        else DEFAULT_PORT_UAPI_HTTP
                    )
                elif self._data.get(CONF_USE_SSL, False):
                    self._data[CONF_PORT] = DEFAULT_PORT_UBUS_SSL
                else:
                    self._data[CONF_PORT] = DEFAULT_PORT_UBUS

            self._connection_form = self.async_step_credentials
            return await self.async_step_test_connection()

        host = self._data.get(CONF_HOST, "")
        connection_type = self._data.get(CONF_CONNECTION_TYPE, CONNECTION_TYPE_UBUS)

        # Determine if we have a hint
        auto_detected_info = ""
        if any(r["host"] == host for r in self._discovered_routers):
            hostname = self._discovered_name or host
            auto_detected_info = f"💡 Auto-detected: **{hostname}** ({host})"

        return self.async_show_form(
            step_id="credentials",
            data_schema=self._async_credentials_schema(),
            errors=errors or {},
            description_placeholders={
                "host": host,
                "connection_type": CONNECTION_TYPE_MAP.get(
                    connection_type,
                    connection_type,
                ),
                "auto_detected_info": auto_detected_info,
            },
        )

    def _async_credentials_schema(self) -> vol.Schema:
        """Return the schema for credentials step."""
        connection_type = self._data.get(CONF_CONNECTION_TYPE, CONNECTION_TYPE_UBUS)
        is_ubus = connection_type == CONNECTION_TYPE_UBUS
        is_uapi = connection_type == CONNECTION_TYPE_UAPI

        if is_uapi:
            schema_dict: dict[Any, Any] = {
                vol.Required(
                    CONF_API_TOKEN,
                    default=self._data.get(CONF_API_TOKEN, ""),
                ): str,
                vol.Required(
                    CONF_USE_SSL,
                    default=self._data.get(CONF_USE_SSL, True),
                ): bool,
                vol.Optional(
                    CONF_VERIFY_SSL,
                    default=self._data.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL),
                ): bool,
                vol.Optional(
                    CONF_UAPI_PATH,
                    default=self._data.get(CONF_UAPI_PATH, DEFAULT_UAPI_PATH),
                ): str,
            }
            if CONF_PORT in self._data:
                schema_dict[vol.Optional(CONF_PORT, default=self._data[CONF_PORT])] = (
                    int
                )
            else:
                schema_dict[vol.Optional(CONF_PORT)] = int
            return vol.Schema(schema_dict)

        schema_dict = {
            vol.Required(
                CONF_USERNAME,
                default=self._data.get(CONF_USERNAME, DEFAULT_USERNAME),
            ): str,
            self._secret_field(vol.Required, CONF_PASSWORD): str,
            vol.Required(
                CONF_USE_SSL,
                default=self._data.get(CONF_USE_SSL, DEFAULT_USE_SSL),
            ): bool,
            vol.Optional(
                CONF_VERIFY_SSL,
                default=self._data.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL),
            ): bool,
            vol.Optional(
                CONF_DHCP_SOFTWARE,
                default=self._data.get(CONF_DHCP_SOFTWARE, "auto"),
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=["auto", "dnsmasq", "odhcpd", "none"],
                    translation_key="dhcp_software",
                    mode=selector.SelectSelectorMode.DROPDOWN,
                ),
            ),
        }

        if CONF_PORT in self._data:
            schema_dict[vol.Optional(CONF_PORT, default=self._data[CONF_PORT])] = int
        else:
            schema_dict[vol.Optional(CONF_PORT)] = int

        if is_ubus:
            schema_dict[
                vol.Optional(
                    CONF_UBUS_PATH,
                    default=self._data.get(CONF_UBUS_PATH, DEFAULT_UBUS_PATH),
                )
            ] = str

        return vol.Schema(schema_dict)

    async def async_step_ssh(
        self,
        user_input: dict[str, Any] | None = None,
        errors: dict[str, str] | None = None,
    ) -> ConfigFlowResult:
        """Handle SSH connection step."""
        if user_input is not None:
            self._data.update(self._keep_stored_secrets(user_input))

            if not user_input.get(CONF_PORT):
                self._data[CONF_PORT] = DEFAULT_PORT_SSH

            self._connection_form = self.async_step_ssh
            return await self.async_step_test_connection()

        return self.async_show_form(
            step_id="ssh",
            data_schema=self._async_ssh_schema(),
            errors=errors or {},
            description_placeholders={
                "host": self._data.get(CONF_HOST, ""),
                "security_link": "https://github.com/FaserF/ha-openwrt/blob/main/SECURITY.md",
            },
        )

    def _async_ssh_schema(self) -> vol.Schema:
        """Return the schema for SSH step."""
        return vol.Schema(
            {
                vol.Required(
                    CONF_USERNAME,
                    default=self._data.get(CONF_USERNAME, DEFAULT_USERNAME),
                ): str,
                self._secret_field(vol.Optional, CONF_PASSWORD): str,
                self._secret_field(vol.Optional, CONF_SSH_KEY): str,
                vol.Optional(
                    CONF_DHCP_SOFTWARE,
                    default=self._data.get(CONF_DHCP_SOFTWARE, "auto"),
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=["auto", "dnsmasq", "odhcpd", "none"],
                        translation_key="dhcp_software",
                    ),
                ),
                vol.Optional(
                    CONF_PORT,
                    default=self._data.get(CONF_PORT, DEFAULT_PORT_SSH),
                ): int,
            },
        )

    async def async_step_test_connection(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Test the login from the credentials or SSH form while showing progress."""
        return await self._async_progress("test_connection", self._async_check_login)

    async def _async_check_login(self) -> NextStep:
        """Test the connection and pick the step that follows."""
        error = await self._test_connection(self._data)
        if not error:
            return self._async_connected
        if self._diagnostic_report:
            return self.async_step_diagnostics
        return partial(self._connection_form, errors={"base": error})

    async def _async_connected(self) -> ConfigFlowResult:
        """Go on after a successful connection test."""
        await self._async_set_unique_id_and_check()
        if (
            self._data.get(CONF_CONNECTION_TYPE) != CONNECTION_TYPE_UAPI
            and self._data.get(CONF_USERNAME) == "root"
        ):
            return await self.async_step_provision_user()
        return await self.async_step_permissions()

    def _secret_field(
        self, marker: type[vol.Required | vol.Optional], key: str
    ) -> vol.Marker:
        """Return the schema key of a password or SSH key field.

        Reconfigure leaves it empty: the stored value must not reach the
        browser, where an admin could reveal it. Empty keeps the stored value
        (see _keep_stored_secrets).
        """
        if self.source == SOURCE_RECONFIGURE:
            return vol.Optional(key)
        return marker(key, default=self._data.get(key, ""))

    def _keep_stored_secrets(self, user_input: dict[str, Any]) -> dict[str, Any]:
        """In reconfigure, fill the secret fields left empty from the entry."""
        if self.source != SOURCE_RECONFIGURE:
            return user_input
        stored = self._get_reconfigure_entry().data
        if (
            user_input.get(CONF_PASSWORD)
            and not user_input.get(CONF_SSH_KEY)
            and stored.get(CONF_SSH_KEY)
        ):
            # The SSH client logs in with a stored key and ignores the
            # password, so a new password alone replaces the key
            return {**user_input, CONF_SSH_KEY: ""}
        return {
            **user_input,
            **{
                key: stored[key]
                for key in (CONF_PASSWORD, CONF_SSH_KEY)
                if not user_input.get(key) and key in stored
            },
        }

    async def _test_connection(self, data: dict[str, Any]) -> str | None:
        """Test connection to the device. Returns error key or None on success."""
        self._diagnostic_report = None
        _LOGGER.debug(
            "Starting connection test with data: %s",
            async_redact_data(data, SECRET_KEYS),
        )
        try:
            client = create_client(self.hass, data)
            _LOGGER.debug("Client created: %s", client)
            async with asyncio.timeout(30):
                await self._perform_connection_test(client, data)
            return None
        except Exception as err:
            _LOGGER.exception("Connection test failed: %s", err)
            # Try to run diagnostics if possible, but skip for plain auth errors
            # to avoid overwhelming the user with a report for a simple wrong password.
            if not isinstance(err, AUTH_ERRORS):
                with contextlib.suppress(Exception):
                    if client:
                        results: list[DiagnosticResult] = []
                        try:
                            # A router that stops answering after the login
                            # would hold each check for minutes.
                            async with asyncio.timeout(DIAGNOSTICS_TIMEOUT):
                                results = await client.perform_diagnostics(results)
                        except TimeoutError:
                            # Passed checks alone tell no more than the error,
                            # and would offer a repair nothing asked for.
                            if all(r.status == "PASS" for r in results):
                                results = []
                            else:
                                results.append(
                                    DiagnosticResult(
                                        name="Diagnostics",
                                        status="WARN",
                                        message=(
                                            "The router stopped answering, so the"
                                            " remaining checks were skipped."
                                        ),
                                    )
                                )
                        if results:
                            # Get translations for report
                            translations = await translation.async_get_translations(
                                self.hass, self.hass.config.language, "config", [DOMAIN]
                            )
                            self._diagnostic_report = _generate_diagnostic_report(
                                results, translations
                            )
            return self._handle_test_error(err, data.get(CONF_USERNAME))
        finally:
            await client.disconnect()

    async def _perform_connection_test(self, client: Any, data: dict[str, Any]) -> None:
        """Perform the actual connection and info gathering."""
        await client.connect()
        self._homeassistant_user_exists = False
        if data.get(CONF_USERNAME) == "root":
            with contextlib.suppress(Exception):
                self._homeassistant_user_exists = await client.user_exists(
                    "homeassistant"
                )

        info = await client.get_device_info()
        self._device_info = {
            "hostname": info.hostname,
            "model": info.model,
            "firmware_version": info.firmware_version,
            "mac_address": info.mac_address,
        }

        with contextlib.suppress(Exception):
            self._permissions = await client.check_permissions()
        with contextlib.suppress(Exception):
            self._packages = await client.check_packages()

        # Specific check for restricted Ubus (like Xiaomi firmwares)
        if data.get(CONF_CONNECTION_TYPE) == CONNECTION_TYPE_UBUS:
            try:
                radios = await client.get_wireless_interfaces()
                services = await client.get_services()
                if not radios and not services:
                    self._ubus_restricted = True
                    _LOGGER.info(
                        "Detected restricted Ubus on %s (0 radios, 0 services found)",
                        data.get(CONF_HOST),
                    )
            except Exception:
                self._ubus_restricted = True

    def _handle_test_error(self, err: Exception, username: str | None) -> str:
        """Map connection exceptions to translation keys."""
        return map_test_error(err, username)
