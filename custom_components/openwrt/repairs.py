"""HA Repairs integration for OpenWrt.

Creates actionable repair issues for common problems:
- WAN connectivity loss
- Missing recommended OpenWrt packages
- Outdated firmware warnings
"""

from __future__ import annotations

import inspect
import logging
from typing import Any, cast

from homeassistant.components.repairs import ConfirmRepairFlow, RepairsFlow
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
_SUPPORTS_ISSUE_CONFIG_ENTRY_ID = (
    "config_entry_id" in inspect.signature(ir.async_create_issue).parameters
)


def _async_create_issue(
    hass: HomeAssistant,
    domain: str,
    issue_id: str,
    *,
    config_entry_id: str | None = None,
    **kwargs: Any,
) -> None:
    """Create a repair issue compatible with HA <2026.12 and 2026.12+."""
    if _SUPPORTS_ISSUE_CONFIG_ENTRY_ID and config_entry_id is not None:
        kwargs["config_entry_id"] = config_entry_id
    ir.async_create_issue(hass, domain, issue_id, **kwargs)


ISSUE_WAN_DOWN = "wan_down_{entry_id}"
ISSUE_MISSING_PACKAGES = "missing_packages_{entry_id}"
ISSUE_FIRMWARE_OUTDATED = "firmware_outdated_{entry_id}"
ISSUE_CONNECTION_LOST = "connection_lost_{entry_id}"
ISSUE_RECEIVER_PORT = "receiver_port_{kind}_{entry_id}"
ISSUE_STALE_PERMISSIONS = "stale_permissions_{entry_id}"


@callback
def async_create_stale_permissions_repair(
    hass: HomeAssistant,
    entry: ConfigEntry,
    is_upgrade: bool = False,
) -> None:
    """Create a repair issue for stale permissions."""
    translation_key = "stale_permissions_upgrade" if is_upgrade else "stale_permissions"

    _async_create_issue(
        hass,
        DOMAIN,
        ISSUE_STALE_PERMISSIONS.format(entry_id=entry.entry_id),
        config_entry_id=entry.entry_id,
        is_fixable=True,
        is_persistent=True,
        severity=ir.IssueSeverity.WARNING,
        translation_key=translation_key,
        translation_placeholders={
            "host": entry.data.get("host", "unknown"),
            "username": entry.data.get("username", "homeassistant"),
        },
        data={"entry_id": entry.entry_id},
    )


@callback
def async_delete_entry_repairs(hass: HomeAssistant, entry_id: str) -> None:
    """Remove all entry-scoped repairs when a config entry is deleted."""
    for prefix in (
        "auth_failed_",
        "stale_permissions_",
        "missing_packages_",
        "firmware_outdated_",
        "connection_lost_",
        "receiver_port_syslog_",
        "receiver_port_netflow_",
    ):
        ir.async_delete_issue(hass, DOMAIN, f"{prefix}{entry_id}")


@callback
def async_prune_orphaned_repairs(hass: HomeAssistant) -> None:
    """Remove legacy auth_failed and orphaned entry-scoped repairs."""
    valid_ids = {e.entry_id for e in hass.config_entries.async_entries(DOMAIN)}
    prefixes = (
        "stale_permissions_",
        "missing_packages_",
        "firmware_outdated_",
        "connection_lost_",
        "receiver_port_syslog_",
        "receiver_port_netflow_",
    )
    for domain, issue_id in list(ir.async_get(hass).issues):
        if domain != DOMAIN:
            continue
        if issue_id.startswith("auth_failed_"):
            ir.async_delete_issue(hass, DOMAIN, issue_id)
            continue
        for prefix in prefixes:
            if issue_id.startswith(prefix):
                if issue_id[len(prefix) :] not in valid_ids:
                    ir.async_delete_issue(hass, DOMAIN, issue_id)
                break


@callback
def async_delete_stale_permissions_repair(
    hass: HomeAssistant,
    entry: ConfigEntry,
) -> None:
    """Remove stale permissions issue."""
    ir.async_delete_issue(
        hass,
        DOMAIN,
        ISSUE_STALE_PERMISSIONS.format(entry_id=entry.entry_id),
    )


@callback
def async_create_connection_lost_repair(
    hass: HomeAssistant,
    entry: ConfigEntry,
) -> None:
    """Create a repair issue for connection loss."""
    _async_create_issue(
        hass,
        DOMAIN,
        ISSUE_CONNECTION_LOST.format(entry_id=entry.entry_id),
        config_entry_id=entry.entry_id,
        is_fixable=False,
        is_persistent=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key="connection_lost",
        translation_placeholders={
            "host": entry.data.get("host", "unknown"),
            "entry_title": entry.title,
        },
    )


@callback
def async_delete_connection_lost_repair(
    hass: HomeAssistant,
    entry: ConfigEntry,
) -> None:
    """Remove connection lost issue once reconnected."""
    ir.async_delete_issue(
        hass,
        DOMAIN,
        ISSUE_CONNECTION_LOST.format(entry_id=entry.entry_id),
    )


@callback
def async_create_wan_down_repair(
    hass: HomeAssistant,
    entry: ConfigEntry,
) -> None:
    """Create a repair issue for WAN connectivity loss."""
    _async_create_issue(
        hass,
        DOMAIN,
        ISSUE_WAN_DOWN.format(entry_id=entry.entry_id),
        config_entry_id=entry.entry_id,
        is_fixable=False,
        is_persistent=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key="wan_down",
        translation_placeholders={
            "host": entry.data.get("host", "unknown"),
            "entry_title": entry.title,
        },
    )


@callback
def async_delete_wan_down_repair(
    hass: HomeAssistant,
    entry: ConfigEntry,
) -> None:
    """Remove WAN down issue once connectivity is restored."""
    ir.async_delete_issue(
        hass,
        DOMAIN,
        ISSUE_WAN_DOWN.format(entry_id=entry.entry_id),
    )


@callback
def async_create_receiver_port_repair(
    hass: HomeAssistant,
    entry: ConfigEntry,
    kind: str,
    port: int,
    error: str,
) -> None:
    """Create a repair issue for a syslog or NetFlow port that cannot be opened."""
    _async_create_issue(
        hass,
        DOMAIN,
        ISSUE_RECEIVER_PORT.format(kind=kind, entry_id=entry.entry_id),
        config_entry_id=entry.entry_id,
        is_fixable=False,
        is_persistent=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key=f"receiver_port_{kind}",
        translation_placeholders={
            "entry_title": entry.title,
            "port": str(port),
            "error": error,
        },
    )


@callback
def async_delete_receiver_port_repair(
    hass: HomeAssistant,
    entry: ConfigEntry,
    kind: str,
) -> None:
    """Remove the port issue once the port is open or no longer wanted."""
    ir.async_delete_issue(
        hass,
        DOMAIN,
        ISSUE_RECEIVER_PORT.format(kind=kind, entry_id=entry.entry_id),
    )


@callback
def async_create_missing_packages_repair(
    hass: HomeAssistant,
    entry: ConfigEntry,
    packages: list[str],
) -> None:
    """Create a repair issue for missing recommended OpenWrt packages."""
    _async_create_issue(
        hass,
        DOMAIN,
        ISSUE_MISSING_PACKAGES.format(entry_id=entry.entry_id),
        config_entry_id=entry.entry_id,
        is_fixable=False,
        is_persistent=True,
        severity=ir.IssueSeverity.WARNING,
        translation_key="missing_packages",
        translation_placeholders={
            "host": entry.data.get("host", "unknown"),
            "packages": ", ".join(packages),
        },
    )


class RestartConfirmRepairFlow(RepairsFlow):
    """Confirm restarting Home Assistant after an integration update."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> Any:
        return await self.async_step_confirm(user_input)

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> Any:
        if user_input is not None:
            await self.hass.services.async_call("homeassistant", "restart")
            return self.async_create_entry(title="", data={})
        return self.async_show_form(step_id="confirm")


async def async_create_fix_flow(
    hass: HomeAssistant,
    issue_id: str,
    data: dict[str, Any] | None,
) -> RepairsFlow:
    """Create a repair flow for fixable issues."""
    if issue_id.startswith("restart_required_"):
        return RestartConfirmRepairFlow()
    if issue_id.startswith("stale_permissions_"):
        return StalePermissionsRepairFlow(issue_id, data)
    return ConfirmRepairFlow()


class StalePermissionsRepairFlow(RepairsFlow):
    """Handler for stale permissions repair flow - re-provisions the user."""

    def __init__(self, issue_id: str, data: dict[str, Any] | None) -> None:
        """Initialize."""
        self.issue_id = issue_id
        self.data = data
        self._root_data: dict[str, Any] = {}

    async def async_step_init(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> FlowResult:
        """Handle the init step."""
        entry_id = self.data.get("entry_id") if self.data else None
        if not entry_id:
            # More robust extraction: everything after the last underscore
            entry_id = self.issue_id.rsplit("_", 1)[-1]

        if not entry_id:
            _LOGGER.error("Failed to extract entry_id from issue_id: %s", self.issue_id)
            return self.async_abort(reason="unknown_error")

        entry = self.hass.config_entries.async_get_entry(str(entry_id))
        if not entry:
            _LOGGER.error("Config entry %s not found for repair flow", entry_id)
            return self.async_abort(reason="unknown_error")

        if user_input is not None:
            return await self.async_step_root_login()

        return self.async_show_form(
            step_id="init",
            description_placeholders={
                "host": entry.data.get("host", "unknown"),
                "username": entry.data.get("username", "homeassistant"),
            },
        )

    async def async_step_root_login(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> FlowResult:
        """Ask for root credentials."""
        import voluptuous as vol
        from homeassistant.const import CONF_PASSWORD, CONF_USERNAME

        from .coordinator import create_client

        errors: dict[str, str] = {}
        entry_id = self.data.get("entry_id") if self.data else None
        if not entry_id:
            # More robust extraction: everything after the last underscore
            entry_id = self.issue_id.rsplit("_", 1)[-1]

        if not entry_id:
            return self.async_abort(reason="unknown_error")
        entry = self.hass.config_entries.async_get_entry(str(entry_id))
        if not entry:
            return self.async_abort(reason="unknown_error")

        if user_input is not None:
            root_data = dict(entry.data)
            root_data[CONF_USERNAME] = user_input.get(CONF_USERNAME, "root")
            root_data[CONF_PASSWORD] = user_input[CONF_PASSWORD]

            client = create_client(self.hass, root_data)
            try:
                await client.connect()
                # Provision the user again with EXISTING credentials
                ha_username = entry.data.get(CONF_USERNAME, "homeassistant")
                ha_password = cast(str, entry.data.get(CONF_PASSWORD, ""))

                success, error = await client.provision_user(ha_username, ha_password)
                if success:
                    # We didn't change the password, so just reload or just mark as fixed
                    await self.hass.config_entries.async_reload(entry.entry_id)
                    return self.async_create_entry(title="", data={})
                errors["base"] = "provision_failed"
                _LOGGER.error("Provisioning failed during repair: %s", error)
            except Exception:
                _LOGGER.exception("Failed to connect as root")
                errors["base"] = "cannot_connect"
            finally:
                await client.disconnect()

        return self.async_show_form(
            step_id="root_login",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_USERNAME, default="root"): str,
                    vol.Required(CONF_PASSWORD): str,
                }
            ),
            errors=errors,
            description_placeholders={"host": entry.data.get(CONF_HOST, "unknown")},
        )
