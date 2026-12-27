# mypy: disable-error-code="attr-defined"
"""ASU build, router boot info, and pre-upgrade backup mixin."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import shlex
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from homeassistant.exceptions import HomeAssistantError

from .const import CONF_ASU_URL, DEFAULT_ASU_URL
from .helpers.asu import AsuClient, sysupgrade_image_types

_LOGGER = logging.getLogger(__name__)

# Package names the ASU server accepts (its request schema: ^[\w.,-]*$)
ASU_PACKAGE_NAME = re.compile(r"[\w.,-]+", re.ASCII)

MANUAL_UPGRADE_HINT = (
    "Upgrade by hand with owut or the LuCI Attended Sysupgrade page, which "
    "keep your installed packages."
)


class FirmwareInstallMixin:
    """ASU build and backup helpers for OpenWrtUpdateEntity."""

    async def _async_asu_packages(self) -> list[str]:
        """Return the package list to send with an ASU build request.

        Like owut and the LuCI ASU page, send the explicitly installed set
        (/etc/apk/world, or opkg's user-installed packages). The full
        installed list is the fallback when that cannot be read. An empty
        list is refused: with diff_packages, ASU would build the stock set.
        """
        client = self.coordinator.client
        try:
            packages = await client.get_user_installed_packages()
            if packages is None:
                _LOGGER.debug(
                    "Explicitly installed packages unreadable; "
                    "using the full installed list for ASU"
                )
                packages = await client.get_installed_packages()
            elif "base-files" not in packages:
                _LOGGER.warning(
                    "Explicitly installed package list omits 'base-files' "
                    "(common on opkg images); falling back to full installed "
                    "package list for ASU safety"
                )
                full_packages = await client.get_installed_packages()
                if full_packages:
                    packages = full_packages
        except Exception as err:
            msg = f"Could not read the installed packages from the router: {err}"
            raise HomeAssistantError(msg) from err
        packages = [p for p in packages or [] if isinstance(p, str) and p]
        if not packages:
            msg = (
                "Could not read the installed packages from the router, "
                "so an ASU image would not include them. Aborting."
            )
            raise HomeAssistantError(msg)
        if "base-files" not in packages:
            msg = (
                "Cannot request an ASU build: essential base package 'base-files' "
                "is missing from the detected package list, which would produce "
                "an unbootable or networkless image. " + MANUAL_UPGRADE_HINT
            )
            raise HomeAssistantError(msg)
        _LOGGER.info(
            "Prepared %d packages for ASU build: %s",
            len(packages),
            ", ".join(packages[:20]) + ("..." if len(packages) > 20 else ""),
        )
        # ASU rejects (422) any name outside this pattern; say which one
        # instead of sending a request that fails.
        invalid = [p for p in packages if not ASU_PACKAGE_NAME.fullmatch(p)]
        if invalid:
            msg = (
                "Cannot request an ASU build: these installed package entries "
                f"are not valid package names: {', '.join(invalid)}. "
                + MANUAL_UPGRADE_HINT
            )
            raise HomeAssistantError(msg)
        return packages

    async def _async_install_asu(self, data: Any, packages: list[str]) -> None:
        """Request an ASU build with the router's packages and flash it."""
        version = data.asu_target_version or data.firmware_latest_version
        _LOGGER.info("Initiating ASU custom firmware build for %s", version)
        try:
            entry = self.coordinator.config_entry
            asu_url = entry.options.get(
                CONF_ASU_URL, entry.data.get(CONF_ASU_URL, DEFAULT_ASU_URL)
            )
            asu_client = AsuClient(self.hass, asu_url)

            target = self.coordinator._get_target(data.device_info.target)
            efi, rootfs_type = await self._async_router_boot_info()
            request_hash = await asu_client.request_build(
                version=version,
                target=target,
                board_name=data.asu_profile or data.device_info.board_name,
                packages=packages,
            )

            _LOGGER.info(
                "ASU build requested (hash: %s). Waiting for image...",
                request_hash,
            )
            image = await asu_client.poll_build_status(
                request_hash,
                image_types=sysupgrade_image_types(target, efi),
                rootfs_type=rootfs_type,
            )

            _LOGGER.info(
                "ASU build complete. Flashing image from: %s",
                image.url,
            )
            # The router checks the image against the sha256 the ASU server
            # published for it.
            since = self.hass.loop.time()
            await self.coordinator.client.install_firmware(
                image.url,
                keep_settings=True,
                force=False,
                sha256=image.sha256,
            )
            # install_firmware returns once sysupgrade has started, possibly
            # after the router is already back, so it rebooted after `since`
            self.coordinator.async_set_rebooting(since)

        except Exception as err:
            _LOGGER.exception("ASU firmware update failed")
            msg = f"ASU firmware update failed: {err}"
            raise HomeAssistantError(msg) from err

    async def _async_router_boot_info(self) -> tuple[bool, str]:
        """Return whether the router booted via EFI, and its root filesystem.

        Both decide which ASU image to flash: x86-style targets need the
        combined image that matches the boot mode, and the image should keep
        the router's filesystem (rootfs_type, as owut reads it). Unknown
        values fall back to a legacy boot and the default filesystem.
        """
        try:
            output = await self.coordinator.client.execute_command(
                "[ -d /sys/firmware/efi ] && echo __OPENWRT_HA_EFI__; "
                'echo "__OPENWRT_HA_ROOTFS__$(ubus call system board 2>/dev/null '
                "| jsonfilter -e '@.rootfs_type' 2>/dev/null)\""
            )
        except Exception as err:
            _LOGGER.debug("Could not read the boot mode and root filesystem: %s", err)
            return False, ""
        output = output if isinstance(output, str) else ""
        match = re.search(r"__OPENWRT_HA_ROOTFS__([a-z0-9]*)", output)
        return "__OPENWRT_HA_EFI__" in output, match.group(1) if match else ""

    async def _async_perform_backup(self) -> None:
        """Perform a backup and download it to HA."""
        _LOGGER.info("Performing automatic backup before firmware update...")
        try:
            # Create backup on router
            remote_path = await self.coordinator.client.create_backup()
            if not remote_path:
                msg = "Failed to create backup on router"
                _LOGGER.error(msg)
                raise HomeAssistantError(msg)

            backup_dir = Path(self.hass.config.path("backups", "openwrt"))
            await asyncio.to_thread(backup_dir.mkdir, parents=True, exist_ok=True)

            local_filename = Path(remote_path).name
            local_path = str(backup_dir / local_filename)

            # Download to HA
            success = await self.coordinator.client.download_file(
                remote_path,
                local_path,
            )
            if success:
                _LOGGER.info("Backup successfully saved to: %s", local_path)
                try:
                    raw = await asyncio.to_thread(Path(local_path).read_bytes)
                    self.hass.bus.async_fire(
                        "faserf_backup_created",
                        {
                            "domain": "openwrt",
                            "filename": local_filename,
                            "relative_path": f"backups/openwrt/{local_filename}",
                            "path": local_path,
                            "size_bytes": len(raw),
                            "sha256": hashlib.sha256(raw).hexdigest(),
                            "created_at": datetime.now(UTC).isoformat(),
                            "pre_update": True,
                            "cloud_native": False,
                            "metadata": {"source": "sysupgrade"},
                        },
                    )
                except Exception as exc:  # noqa: BLE001
                    _LOGGER.debug("Could not emit backup created event: %s", exc)
                # Cleanup remote file
                await self.coordinator.client.execute_command(
                    f"rm {shlex.quote(remote_path)}"
                )
            else:
                msg = f"Failed to download backup from router to {local_path}"
                _LOGGER.error(msg)
                raise HomeAssistantError(msg)

        except Exception as err:
            _LOGGER.exception("Automatic backup failed")
            if isinstance(err, HomeAssistantError):
                raise
            msg = f"Automatic backup failed: {err}"
            raise HomeAssistantError(msg) from err
