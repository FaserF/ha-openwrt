# mypy: disable-error-code="attr-defined"
"""Custom GitHub firmware update checking mixin for OpenWrt coordinator."""

from __future__ import annotations

import contextlib
import logging
import re
from typing import Any

import aiohttp
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from ..api.base import OpenWrtData
from ..github_api_base import async_github_api_get_json

_LOGGER = logging.getLogger(__name__)


class CustomFirmwareMixin:
    """Mixin for checking custom firmware updates from GitHub repositories."""

    async def _check_custom_firmware_update(
        self,
        data: OpenWrtData,
        repo_input: str,
    ) -> None:
        """Check for firmware updates from a custom GitHub repository."""
        data.is_custom_build = True
        owner, repo = self._parse_repo(repo_input)
        if not owner or not repo:
            return

        router_hash = self._get_router_hash(data)
        _LOGGER.debug(
            "Checking custom firmware for %s/%s (router hash: %s)",
            owner,
            repo,
            router_hash,
        )

        session = async_get_clientsession(self.hass)
        headers = {"Accept": "application/vnd.github+json"}

        # 1. Get releases (local token -> HA Sentinel proxy -> anonymous)
        with contextlib.suppress(Exception):
            rel_status, releases, _rel_hdrs = await async_github_api_get_json(
                self.hass,
                f"/repos/{owner}/{repo}/releases",
                entry=getattr(self, "config_entry", None),
                timeout=10.0,
                session=session,
            )
            if rel_status != 200 or not isinstance(releases, list) or not releases:
                return

            # 2. Try to identify current version by commit hash if unknown
            if router_hash:
                tag_name = await self._find_tag_by_hash(
                    owner, repo, router_hash, headers, session
                )
                if tag_name:
                    data.firmware_current_version = tag_name

            # 3. Find the latest release that contains a matching sysupgrade image for this router
            matching_release = None
            for release in releases:
                if self._release_has_matching_asset(data, release):
                    matching_release = release
                    break

            # Fallback to the first release if no specific asset match is found
            target_release = matching_release or releases[0]

            latest_tag = target_release.get("tag_name", "")
            latest_version = self._get_latest_version_string(target_release)

            data.firmware_latest_version = latest_version
            data.firmware_release_url = target_release.get("html_url", "")

            # 4. Check if upgradable
            if (
                data.firmware_current_version == latest_tag
                or data.firmware_current_version == target_release.get("name")
            ):
                is_upgradable = False
            else:
                is_upgradable = self._version_is_newer(
                    data.firmware_current_version or "", latest_tag
                )
                if not is_upgradable and latest_version != latest_tag:
                    is_upgradable = self._version_is_newer(
                        data.firmware_current_version or "", latest_version
                    )
            data.firmware_upgradable = is_upgradable

            # 5. Find sysupgrade image and checksum from the target release
            await self._process_custom_release_assets(data, target_release, session)

    def _get_router_hash(self, data: OpenWrtData) -> str:
        """Extract commit hash from revision string."""
        revision = data.device_info.release_revision
        if revision and "-" in revision:
            return revision.split("-")[-1].strip()
        return ""

    async def _find_tag_by_hash(
        self,
        owner: str,
        repo: str,
        router_hash: str,
        headers: dict,
        session: aiohttp.ClientSession,
    ) -> str | None:
        """Find a GitHub tag that matches the router's commit hash."""
        with contextlib.suppress(Exception):
            del headers
            t_status, tags, _t_hdrs = await async_github_api_get_json(
                self.hass,
                f"/repos/{owner}/{repo}/tags?per_page=100",
                entry=getattr(self, "config_entry", None),
                timeout=10.0,
                session=session,
            )
            if t_status == 200 and isinstance(tags, list):
                for tag in tags:
                    sha = tag.get("commit", {}).get("sha", "")
                    if sha.startswith(router_hash):
                        return str(tag.get("name"))
        return None

    def _get_latest_version_string(self, release: dict[str, Any]) -> str:
        """Format the latest version string from release info."""
        tag = release.get("tag_name", "")
        if "SNAPSHOT" not in tag.upper():
            return tag

        published = release.get("published_at", "")
        commit = release.get("target_commitish", "")
        if commit and len(commit) >= 7:
            return f"{tag} ({commit[:7]})"
        if published:
            return f"{tag} ({published.split('T')[0]})"
        return tag

    def _release_has_matching_asset(
        self, data: OpenWrtData, release: dict[str, Any]
    ) -> bool:
        """Check if a release contains a sysupgrade asset matching the router."""
        assets = release.get("assets", [])
        pattern = self._build_sysupgrade_pattern(data)
        board_name = data.device_info.board_name or ""
        board = board_name.replace(",", "_").replace(" ", "_")

        for asset in assets:
            name = asset.get("name", "")
            if pattern and re.match(pattern, name, re.IGNORECASE):
                return True
            if board and board in name and "sysupgrade" in name:
                return True

        return False

    async def _process_custom_release_assets(
        self, data: OpenWrtData, release: dict[str, Any], session: aiohttp.ClientSession
    ) -> None:
        """Find the best sysupgrade asset and its checksum from release."""
        assets = release.get("assets", [])
        pattern = self._build_sysupgrade_pattern(data)
        best_asset = None
        sha_url = None

        for asset in assets:
            name = asset.get("name", "")
            if "sha256sum" in name.lower() or name == "sha256sums":
                sha_url = asset.get("browser_download_url")
            if pattern and re.match(pattern, name, re.IGNORECASE):
                best_asset = asset

        if not best_asset:
            board_name = data.device_info.board_name or ""
            board = board_name.replace(",", "_").replace(" ", "_")
            for asset in assets:
                if board in asset.get("name", "") and "sysupgrade" in asset.get(
                    "name", ""
                ):
                    best_asset = asset
                    break

        if best_asset:
            new_url = best_asset.get("browser_download_url")
            if new_url != data.firmware_install_url:
                # The checksum carried over from the last poll belongs to the
                # previous image; keep it only while the URL is unchanged.
                data.firmware_checksum = ""
            data.firmware_install_url = new_url
            if sha_url:
                await self._fetch_custom_checksum(
                    data, sha_url, best_asset.get("name", ""), session
                )

    async def _fetch_custom_checksum(
        self,
        data: OpenWrtData,
        sha_url: str,
        asset_name: str,
        session: aiohttp.ClientSession,
    ) -> None:
        """Fetch and parse checksum file from GitHub."""
        with contextlib.suppress(Exception):
            async with session.get(
                sha_url, timeout=aiohttp.ClientTimeout(total=10)
            ) as resp:
                if resp.status == 200:
                    content = await resp.text()
                    for line in content.splitlines():
                        # "<sha256>  <name>" or "<sha256> *<name>" (binary mode).
                        # Match the file name exactly: a substring match would
                        # also hit e.g. "<name>.sig" or a longer file name.
                        parts = line.split()
                        if len(parts) >= 2 and parts[-1].lstrip("*") == asset_name:
                            data.firmware_checksum = parts[0]
                            break
