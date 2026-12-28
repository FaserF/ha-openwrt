"""Update platform for OpenWrt integration.

Provides a unified firmware update entity that supports both official
OpenWrt releases and custom repository sources.
"""

from __future__ import annotations

import logging
import shlex
from typing import Any

from homeassistant.components.update import (
    UpdateDeviceClass,
    UpdateEntity,
    UpdateEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    ASU_STATUS_AVAILABLE,
    ASU_STATUS_TEMPORARILY_UNAVAILABLE,
    CONF_ASU_URL,  # noqa: F401
    CONF_AUTO_BACKUP,
    CONF_CHECK_FIRMWARE_UPDATES,
    CONF_CONNECTION_TYPE,
    CONNECTION_TYPE_UAPI,
    DATA_COORDINATOR,
    DEFAULT_ASU_URL,  # noqa: F401
    DEFAULT_CHECK_FIRMWARE_UPDATES,
    DOMAIN,
)
from .coordinator import OpenWrtDataCoordinator
from .helpers.asu import AsuClient, sysupgrade_image_types  # noqa: F401
from .self_update_base import async_setup_self_update
from .update_base import FaserFUpdateEntityMixin
from .update_install import ASU_PACKAGE_NAME as ASU_PACKAGE_NAME
from .update_install import MANUAL_UPGRADE_HINT as MANUAL_UPGRADE_HINT
from .update_install import FirmwareInstallMixin
from .update_release_notes import FirmwareReleaseNotesMixin

_LOGGER = logging.getLogger(__name__)

# Install modes returned by OpenWrtUpdateEntity._install_plan
INSTALL_ASU = "asu"
INSTALL_STOCK = "stock"
INSTALL_CUSTOM = "custom"
INSTALL_NONE = "none"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up update entities."""
    coordinator: OpenWrtDataCoordinator = hass.data[DOMAIN][entry.entry_id][
        DATA_COORDINATOR
    ]

    tracked_keys: set[str] = set()

    def _async_add_new_entities() -> None:
        if not coordinator.data:
            return

        new_entities: list[UpdateEntity] = []

        # 1. Add firmware update entity
        fw_key = f"{entry.entry_id}_firmware_update"
        check_enabled = (
            entry.options.get(
                CONF_CHECK_FIRMWARE_UPDATES, DEFAULT_CHECK_FIRMWARE_UPDATES
            )
            and entry.data.get(CONF_CONNECTION_TYPE) != CONNECTION_TYPE_UAPI
        )
        if check_enabled and fw_key not in tracked_keys:
            perms = coordinator.data.permissions
            if perms.read_system:
                tracked_keys.add(fw_key)
                new_entities.append(OpenWrtUpdateEntity(coordinator, entry))

        # 2. Add package update entities
        for pkg_name, latest_ver in coordinator.data.upgradeable_packages.items():
            pkg_key = f"{entry.entry_id}_pkg_update_{pkg_name}"
            if pkg_key not in tracked_keys:
                tracked_keys.add(pkg_key)
                new_entities.append(
                    OpenWrtPackageUpdateEntity(coordinator, entry, pkg_name, latest_ver)
                )

        if new_entities:
            async_add_entities(new_entities)

    _async_add_new_entities()
    await async_setup_self_update(hass, entry, async_add_entities)
    entry.async_on_unload(coordinator.async_add_listener(_async_add_new_entities))


class OpenWrtUpdateEntity(
    FaserFUpdateEntityMixin,
    FirmwareInstallMixin,
    FirmwareReleaseNotesMixin,
    CoordinatorEntity[OpenWrtDataCoordinator],
    UpdateEntity,
):
    """Representation of an OpenWrt firmware update."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_translation_key = "firmware_update"
    _attr_device_class = UpdateDeviceClass.FIRMWARE
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        coordinator: OpenWrtDataCoordinator,
        entry: ConfigEntry,
    ) -> None:
        """Initialize."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_firmware_update"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, coordinator.router_id)},
        }
        self._in_progress = False

    @property
    def supported_features(self) -> UpdateEntityFeature:
        """Return supported features."""
        features = UpdateEntityFeature.RELEASE_NOTES | UpdateEntityFeature.BACKUP
        data = self.coordinator.data
        if not data:
            return features

        mode, _ = self._install_plan(data)
        can_install = mode != INSTALL_NONE

        if can_install:
            features |= UpdateEntityFeature.INSTALL

        return features

    @property
    def _update_available_hint(self) -> bool:
        """Return True if the coordinator determined a firmware upgrade is available."""
        return bool(self.coordinator.data and self.coordinator.data.firmware_upgradable)

    @property
    def installed_version(self) -> str | None:
        """Return the installed firmware version."""
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.firmware_current_version or None

    @property
    def latest_version(self) -> str | None:
        """Return the latest available firmware version."""
        if self.coordinator.data is None:
            return None

        # Keep latest_version unknown until the first remote firmware check
        # succeeds so Home Assistant preserves skipped_version across restarts.
        if (
            not getattr(self.coordinator, "_firmware_checked", True)
            and not self.coordinator.data.firmware_latest_version
        ):
            return None

        # If we determined the latest remote version is not newer than our
        # current system, we are up to date
        if not self.coordinator.data.firmware_upgradable:
            return self.installed_version

        latest = self.coordinator.data.firmware_latest_version
        if not latest:
            return self.installed_version
        return latest

    @property
    def release_url(self) -> str | None:
        """Return the release URL."""
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.firmware_release_url or None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return extra state attributes."""
        if self.coordinator.data is None:
            return {}

        data = self.coordinator.data
        attrs = {
            "is_custom_build": data.is_custom_build,
            "target": data.device_info.target,
            "board_name": data.device_info.board_name,
            "asu_supported": data.asu_supported,
            "asu_update_available": data.asu_update_available,
        }

        if data.asu_status:
            attrs["asu_status"] = data.asu_status
            attrs["asu_status_reason"] = data.asu_status_reason

        if data.asu_image_status:
            attrs["asu_image_status"] = data.asu_image_status

        if data.firmware_checksum:
            attrs["sha256_checksum"] = data.firmware_checksum

        return attrs

    def _check_installability(self, data: Any) -> tuple[bool, str]:
        """Check if firmware can be installed automatically."""
        mode, reason = self._install_plan(data)
        return mode != INSTALL_NONE, reason

    def _install_plan(self, data: Any) -> tuple[str, str]:
        """Decide how this update would be installed, or why it cannot be.

        The plain downloads.openwrt.org image only contains the default
        packages, so flashing it removes everything the user added. It is
        therefore never used when ASU can (or soon will) build an image for
        this router; that case is ASU or nothing. When ASU does not support
        the board, the stock image is still subject to the package check in
        async_install.
        """
        if data.is_custom_build:
            if data.firmware_install_url:
                return INSTALL_CUSTOM, ""
            return INSTALL_NONE, (
                "No matching firmware image was found in the configured "
                "custom repository."
            )

        status = data.asu_status
        if status == ASU_STATUS_AVAILABLE:
            if not data.asu_update_available:
                return INSTALL_NONE, (
                    "Attended Sysupgrade (ASU) supports this device but offers "
                    "no newer build for it. The plain OpenWrt image is not used "
                    "on ASU-capable devices because it would remove every "
                    "package you installed. " + MANUAL_UPGRADE_HINT
                )
            # Home Assistant talks to the ASU server and the router only runs
            # sysupgrade, so the router needs no ASU package (SSH never did).
            return INSTALL_ASU, ""

        if status == ASU_STATUS_TEMPORARILY_UNAVAILABLE:
            return INSTALL_NONE, (
                f"Attended Sysupgrade (ASU) is temporarily unavailable: "
                f"{data.asu_status_reason}. Installation stays disabled rather "
                f"than falling back to the plain OpenWrt image, which would "
                f"remove every package you installed. Try again later. "
                + MANUAL_UPGRADE_HINT
            )

        if data.firmware_install_url:
            return INSTALL_STOCK, ""
        return INSTALL_NONE, (
            "No direct installation URL is available for this update or "
            "your device does not support Attended Sysupgrade (ASU)."
        )

    async def async_install(
        self,
        version: str | None,
        backup: bool,  # noqa: FBT001
        **kwargs: Any,
    ) -> None:
        """Install the latest firmware version."""
        if self._in_progress:
            _LOGGER.warning("Firmware update is already in progress.")
            return

        self._in_progress = True
        try:
            data = self.coordinator.data
            if not data:
                msg = "No data available to process firmware update."
                raise HomeAssistantError(msg)

            mode, reason = self._install_plan(data)
            if mode == INSTALL_NONE:
                raise HomeAssistantError(reason)

            packages: list[str] = []
            if mode == INSTALL_ASU:
                packages = await self._async_asu_packages()

            if mode == INSTALL_STOCK:
                extra = await self.coordinator.async_get_non_default_packages(data)
                if extra is None:
                    msg = (
                        "Refusing to flash the plain OpenWrt image: could not "
                        "confirm that the router has no packages beyond the "
                        "stock image, and flashing it would remove them. "
                        + MANUAL_UPGRADE_HINT
                    )
                    raise HomeAssistantError(msg)
                if extra:
                    shown = ", ".join(extra[:15])
                    if len(extra) > 15:
                        shown += f" and {len(extra) - 15} more"
                    msg = (
                        "Refusing to flash the plain OpenWrt image: it would "
                        f"remove these installed packages: {shown}. "
                        + MANUAL_UPGRADE_HINT
                    )
                    raise HomeAssistantError(msg)

            # Check for explicit backup flag or auto-backup option
            auto_backup = self.coordinator.config_entry.options.get(
                CONF_AUTO_BACKUP, True
            )
            if backup or auto_backup:
                await self._async_perform_backup()

            if mode == INSTALL_ASU:
                await self._async_install_asu(data, packages)
                return

            # Stock (verified above) or custom repository image
            url = data.firmware_install_url
            _LOGGER.info("Initiating firmware installation from: %s", url)
            try:
                # Never force (-F): sysupgrade's own image/board checks are the
                # last guard against a wrong image. Images are verified against
                # the published sha256 (profiles.json for official images, the
                # release's sha256sums for custom repositories) when present.
                checksum = data.firmware_checksum
                if not checksum:
                    _LOGGER.warning(
                        "No SHA256 checksum published for %s; flashing without "
                        "checksum verification",
                        url,
                    )
                since = self.hass.loop.time()
                await self.coordinator.client.install_firmware(
                    url, keep_settings=True, force=False, sha256=checksum
                )
                # install_firmware returns once sysupgrade has started, possibly
                # after the router is already back, so it rebooted after `since`
                self.coordinator.async_set_rebooting(since)
            except Exception as err:
                msg = f"Failed to initiate firmware installation: {err}"
                raise HomeAssistantError(msg) from err
        finally:
            self._in_progress = False


class OpenWrtPackageUpdateEntity(
    CoordinatorEntity[OpenWrtDataCoordinator], UpdateEntity
):
    """Representation of an OpenWrt package update."""

    _attr_has_entity_name = True
    _attr_entity_registry_enabled_default = False
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        coordinator: OpenWrtDataCoordinator,
        entry: ConfigEntry,
        package_name: str,
        latest_version: str,
    ) -> None:
        """Initialize."""
        super().__init__(coordinator)
        self._package_name = package_name
        self._latest_version = latest_version
        self._attr_name = f"Package {package_name}"
        self._attr_unique_id = f"{entry.entry_id}_pkg_update_{package_name}"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, coordinator.router_id)},
        }

    @property
    def supported_features(self) -> UpdateEntityFeature:
        """Return supported features."""
        return UpdateEntityFeature.INSTALL

    @property
    def _update_available_hint(self) -> bool:
        """Return True only if this package is still listed as upgradeable."""
        if self.coordinator.data is None:
            return False
        return self._package_name in self.coordinator.data.upgradeable_packages

    @property
    def installed_version(self) -> str | None:
        """Return the installed version marker (or latest when no longer upgradeable)."""
        if self.coordinator.data is not None and self._package_name not in self.coordinator.data.upgradeable_packages:
            return self._latest_version
        return "outdated"

    @property
    def latest_version(self) -> str | None:
        """Return the latest version."""
        if self.coordinator.data is None:
            return self._latest_version
        return self.coordinator.data.upgradeable_packages.get(
            self._package_name, self._latest_version
        )

    async def async_install(
        self, version: str | None, backup: bool, **kwargs: Any
    ) -> None:
        """Install package update."""
        client = self.coordinator.client
        try:
            script = (
                f"if command -v apk >/dev/null 2>&1; then "
                f"  apk add --upgrade {shlex.quote(self._package_name)}; "
                f"elif command -v opkg >/dev/null 2>&1; then "
                f"  opkg install {shlex.quote(self._package_name)}; "
                f"fi"
            )
            await client.execute_command(script)
            await self.coordinator.async_request_refresh()
        except Exception as err:
            raise HomeAssistantError(
                f"Failed to install package {self._package_name}: {err}"
            ) from err
