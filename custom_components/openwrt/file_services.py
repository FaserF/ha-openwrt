"""File-reading service handler for the OpenWrt integration."""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import TYPE_CHECKING

import voluptuous as vol
from homeassistant.core import ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv

from .const import DATA_CLIENT, DOMAIN, SERVICE_READ_FILE

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

MAX_READ_FILE_BYTES = 262144


def _validate_remote_path(raw_path: str) -> str:
    """Validate and normalize an absolute POSIX path on the router."""
    path = raw_path.strip()
    if not path or not path.startswith("/"):
        msg = "Path must be an absolute POSIX path starting with '/'"
        raise vol.Invalid(msg)
    posix_path = PurePosixPath(path)
    if ".." in posix_path.parts:
        msg = "Path traversal ('..') is not allowed"
        raise vol.Invalid(msg)
    return str(posix_path)


def register_read_file_service(hass: HomeAssistant) -> None:
    """Register the openwrt.read_file service."""

    async def _handle_read_file(call: ServiceCall) -> ServiceResponse:
        """Read a file from the OpenWrt router using the authenticated RPC session."""
        entry_id = call.data["entry_id"]
        path = _validate_remote_path(call.data["path"])

        entries = hass.data.get(DOMAIN, {})
        if entry_id not in entries:
            msg = f"Config entry {entry_id} not found"
            raise vol.Invalid(msg)

        client = entries[entry_id][DATA_CLIENT]
        try:
            content = await client.read_file(path)
        except Exception as err:
            msg = f"Failed to read file '{path}': {err}"
            raise HomeAssistantError(msg) from err

        if content is None:
            msg = f"File '{path}' could not be read or access was denied by router ACL"
            raise HomeAssistantError(msg)

        raw_bytes = content.encode("utf-8", errors="replace")
        truncated = len(raw_bytes) > MAX_READ_FILE_BYTES
        if truncated:
            content = raw_bytes[:MAX_READ_FILE_BYTES].decode("utf-8", errors="ignore")

        return {
            "path": path,
            "content": content,
            "truncated": truncated,
        }

    hass.services.async_register(
        DOMAIN,
        SERVICE_READ_FILE,
        _handle_read_file,
        schema=vol.Schema(
            {
                vol.Required("entry_id"): cv.string,
                vol.Required("path"): cv.string,
            }
        ),
        supports_response=SupportsResponse.ONLY,
    )
