# mypy: disable-error-code="attr-defined,has-type,assignment"
from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import socket
from functools import partial
from typing import Any

import aiohttp
import voluptuous as vol
from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigFlowResult,
)
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.redact import async_redact_data

from ..api.base import DiagnosticResult
from ..api.luci_rpc import (
    LuciRpcAuthError,
    LuciRpcConnectionError,
    LuciRpcError,
    LuciRpcPackageMissingError,
    LuciRpcSslError,
    LuciRpcTimeoutError,
)
from ..api.ssh import (
    SshAuthError,
    SshConnectionError,
    SshError,
    SshKeyError,
    SshTimeoutError,
)
from ..api.uapi import (
    UapiAuthError,
    UapiConnectionError,
    UapiError,
    UapiPermissionError,
    UapiSslError,
    UapiTimeoutError,
)
from ..api.ubus import (
    UbusAuthError,
    UbusConnectionError,
    UbusError,
    UbusPackageMissingError,
    UbusPermissionError,
    UbusSslError,
    UbusTimeoutError,
)
from ..const import (
    CONF_API_TOKEN,
    CONF_CONNECTION_TYPE,
    CONF_DHCP_SOFTWARE,
    CONF_SSH_KEY,
    CONF_UAPI_PATH,
    CONF_UBUS_PATH,
    CONF_USE_SSL,
    CONF_VERIFY_SSL,
    CONNECTION_TYPE_LUCI_RPC,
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

# A unique ID in the form dr.format_mac() returns
_MAC_UNIQUE_ID = re.compile(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}")


class AuthFlowMixin:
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
        """Reset the homeassistant account with root credentials.

        For when the stored password no longer works and nobody knows it. It
        runs the same provisioning as the initial setup, shows the new password
        once and saves it in the config entry.
        """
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
        """Return the entry data with the submitted login and no SSH key.

        The SSH client logs in with the key whenever there is one and ignores
        the password. Reauthentication starts because the stored login, key
        included, stopped working, so the password the user typed must count.
        """
        data = {**self._get_reauth_entry().data, **user_input}
        data.pop(CONF_SSH_KEY, None)
        return data

    async def _async_abort_if_other_router(self) -> None:
        """Abort a reauth or reconfigure if another router answers at the host.

        The unique ID is the MAC address the connection test reads. Entries set
        up when no MAC could be read have the host as unique ID until the
        coordinator reads one, and some routers report no MAC: those cannot be
        compared, so they pass instead of being locked out.
        """
        if self.source == SOURCE_RECONFIGURE:
            entry, reason = self._get_reconfigure_entry(), "wrong_router"
        else:
            # Its message points to Reconfigure to change the address
            entry, reason = self._get_reauth_entry(), "unique_id_mismatch"
        mac = self._device_info.get("mac_address")
        if mac and _MAC_UNIQUE_ID.fullmatch(entry.unique_id or ""):
            await self.async_set_unique_id(dr.format_mac(mac))
            self._abort_if_unique_id_mismatch(reason=reason)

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
            if not isinstance(
                err,
                (
                    UbusAuthError,
                    LuciRpcAuthError,
                    SshAuthError,
                    SshKeyError,
                    UapiAuthError,
                ),
            ):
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
        if isinstance(
            err,
            (
                UbusAuthError,
                LuciRpcAuthError,
                SshAuthError,
                SshKeyError,
                UapiAuthError,
            ),
        ):
            _LOGGER.warning("Authentication failed: %s", err)
            return "invalid_auth"
        if isinstance(
            err,
            (
                UbusTimeoutError,
                LuciRpcTimeoutError,
                SshTimeoutError,
                UapiTimeoutError,
                TimeoutError,
            ),
        ):
            _LOGGER.warning("Timeout during test: %s", err)
            return "timeout"
        if isinstance(
            err,
            (
                UbusConnectionError,
                LuciRpcConnectionError,
                SshConnectionError,
                UapiConnectionError,
                UbusError,
                LuciRpcError,
                SshError,
                UapiError,
            ),
        ):
            err_str = str(err).lower()
            if (
                "connection refused" in err_str
                or "connect call failed" in err_str
                or "1225" in err_str
            ):
                _LOGGER.error(
                    "Connection refused during setup for user %s. The router's service (uhttpd/nginx or SSH) may be offline/crashed, or firewall rules are blocking the connection.",
                    username,
                )
            elif "404" in err_str or "not found" in err_str:
                _LOGGER.error(
                    "API endpoint not found (HTTP 404) during setup. The required package (uhttpd-mod-ubus or luci-mod-rpc) is likely missing on the router.",
                )
            else:
                _LOGGER.warning("Connection/API error during test: %s", err)
            return "cannot_connect"
        if isinstance(err, (UbusSslError, LuciRpcSslError, UapiSslError)):
            _LOGGER.warning("SSL error: %s", err)
            return "ssl_error"
        if isinstance(err, (UbusPackageMissingError, LuciRpcPackageMissingError)):
            _LOGGER.warning("Package missing: %s", err)
            return "package_missing"
        if isinstance(err, (UbusPermissionError, UapiPermissionError)):
            _LOGGER.warning("Permission error: %s", err)
            return "permission_error"

        _LOGGER.exception(
            "Unexpected error during connection test for %s: %s", username, err
        )
        return "unknown"

    async def _async_probe_openwrt(
        self,
        host: str,
        hostname: str | None = None,
    ) -> list[str]:
        """Probe a host to see if it responds like OpenWrt (LuCI/UBus)."""
        _LOGGER.debug("Probing %s (%s) for OpenWrt endpoints", host, hostname)

        if self._is_excluded(host, hostname):
            return []

        found_methods = []
        session = async_get_clientsession(self.hass)

        # 1. Try LuCI (Main endpoint and static assets)
        if await self._probe_luci(host, session):
            found_methods.append(CONNECTION_TYPE_LUCI_RPC)

        # 2. Try UBus
        if await self._probe_ubus(host, session):
            found_methods.append(CONNECTION_TYPE_UBUS)

        # 3. Try uapi
        if await self._probe_uapi(host, session):
            found_methods.append(CONNECTION_TYPE_UAPI)

        return list(set(found_methods))

    async def _probe_uapi(self, host: str, session: aiohttp.ClientSession) -> bool:
        """Check for uapi REST API presence."""
        for scheme in ("https", "http"):
            url = f"{scheme}://{host}/api/v4/healthz"
            with contextlib.suppress(Exception):
                async with asyncio.timeout(2):
                    async with session.get(url, ssl=False) as resp:
                        if resp.status == 200:
                            data = await resp.json(content_type=None)
                            if isinstance(data, dict) and data.get("status") == "ok":
                                return True
        return False

    async def _probe_luci(self, host: str, session: aiohttp.ClientSession) -> bool:
        """Check for LuCI presence."""
        # Check main CGI endpoint
        luci_url = f"http://{host}/cgi-bin/luci/"
        with contextlib.suppress(Exception):
            async with asyncio.timeout(2):
                async with session.get(luci_url, allow_redirects=True) as resp:
                    server = resp.headers.get("Server", "").lower()
                    if "valetudo" in server or "valetudo" in resp.headers:
                        return False

                    text = await resp.text()
                    # Common non-router exclusions in text
                    if any(
                        s in text.lower()
                        for s in ["valetudo", "dreame", "roborock", "vacuum"]
                    ):
                        return False

                    patterns = [
                        "luci - openwrt",
                        "<title>luci",
                        "ubus rpc",
                        # Not "cgi-bin/luci": error pages often repeat the path
                        # ("Cannot GET /cgi-bin/luci/"). LuCI pages link to
                        # their assets, including the 403 login page.
                        "luci-static/",
                    ]
                    if any(p in text.lower() for p in patterns) or "uhttpd" in server:
                        return True

        # Check static asset fallback
        asset_url = f"http://{host}/luci-static/resources/luci.js"
        with contextlib.suppress(Exception):
            async with asyncio.timeout(2):
                async with session.get(asset_url) as resp:
                    # A catch-all web server answers 200 for any path, so check
                    # that this is LuCI's script: it names its classes "LuCI.*"
                    if resp.status == 200 and "LuCI." in await resp.text():
                        return True

        return False

    async def _probe_ubus(self, host: str, session: aiohttp.ClientSession) -> bool:
        """Check for UBus presence."""
        ubus_url = f"http://{host}/ubus"
        with contextlib.suppress(Exception):
            async with asyncio.timeout(2):
                async with session.post(ubus_url, json={}) as resp:
                    content_type = resp.headers.get("Content-Type", "").lower()
                    server = resp.headers.get("Server", "").lower()

                    if "valetudo" in server or "valetudo" in resp.headers:
                        return False

                    if resp.status in (200, 405):
                        if "json" not in content_type and resp.status == 405:
                            return False

                        if resp.status == 200:
                            text = (await resp.text()).lower()
                            if any(s in text for s in ["valetudo", "vacuum", "dreame"]):
                                return False
                            try:
                                if not isinstance(await resp.json(), dict):
                                    return False
                            except Exception:
                                return False
                        return True

                    # Try specific JSON-RPC check
                    with contextlib.suppress(Exception):
                        if (
                            isinstance(await resp.json(), dict)
                            and "jsonrpc" in await resp.json()
                        ):
                            return True
        return False

    async def _async_discover_router(self) -> str | None:
        """Try to discover an OpenWrt router on common gateway IPs."""
        potential_hosts = ["192.168.1.1", "192.168.0.1", "10.0.0.1"]

        # Try to guess gateway from local IP
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(0.5)
            s.connect(("8.8.8.8", 80))
            local_ip = s.getsockname()[0]
            s.close()

            parts = local_ip.split(".")
            if len(parts) == 4:
                # Common gateway is .1 or .254
                for suffix in ["1", "254"]:
                    gateway_ip = ".".join([*parts[:-1], suffix])
                    if gateway_ip not in potential_hosts:
                        potential_hosts.append(gateway_ip)
        except Exception as err:
            _LOGGER.debug("Could not determine local gateway for discovery: %s", err)

        # Probing in parallel for speed
        tasks = [self._async_probe_openwrt(host) for host in potential_hosts]
        results = await asyncio.gather(*tasks)

        for host, found in zip(potential_hosts, results, strict=False):
            if found:
                return host

        return None
