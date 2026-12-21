"""Tests for firmware update backup failure and URL resolution."""

from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import pytest
from homeassistant.core import HomeAssistant

from custom_components.openwrt.api import firmware_install
from custom_components.openwrt.api.firmware_install import (
    FIRMWARE_JOB_CANCELLED,
    FIRMWARE_JOB_EXIT,
    FIRMWARE_JOB_RUNNING,
    FIRMWARE_JOB_STARTED,
    FIRMWARE_JOB_TOO_LATE,
)
from custom_components.openwrt.coordinator import OpenWrtData, OpenWrtDataCoordinator
from custom_components.openwrt.update import OpenWrtUpdateEntity

SHA = "ab" * 32


class _FakeJobRouter:
    """Answer the detached install's commands the way the router's shell would.

    polls are returned one per poll (an Exception is raised instead), the last
    one repeating; after a cancel, the polls in after_cancel take over. A poll answer that does not end the job gets the running
    marker appended, as the poll command prints it for a live job.
    """

    def __init__(
        self,
        polls: list,
        launch: object = FIRMWARE_JOB_STARTED,
        cancel: object = FIRMWARE_JOB_CANCELLED,
        after_cancel: list | None = None,
    ) -> None:
        self.polls = list(polls)
        self.after_cancel = after_cancel
        self.launch = launch
        self.cancel = cancel
        self.launches: list[str] = []
        self.cancels = 0
        self.poll_count = 0

    async def __call__(self, command: str) -> str:
        if "sysupgrade" in command:
            self.launches.append(command)
            answer = self.launch
        elif FIRMWARE_JOB_TOO_LATE in command:
            self.cancels += 1
            answer = self.cancel
        else:
            self.poll_count += 1
            if self.cancels and self.after_cancel is not None:
                self.polls, self.after_cancel = self.after_cancel, None
            answer = self.polls.pop(0) if len(self.polls) > 1 else self.polls[0]
            if isinstance(answer, str) and FIRMWARE_JOB_EXIT not in answer:
                answer = f"{answer}\n{FIRMWARE_JOB_RUNNING}"
        if isinstance(answer, Exception):
            raise answer
        return answer


# --- ASU image selection and checksum ---


def _asu_done(images: list[dict]) -> dict:
    """An ASU GET /api/v1/build/{hash} response for a finished build."""
    return {"status": 200, "detail": "done", "bin_dir": "f00d", "images": images}


def _install_entity(hass: HomeAssistant, data: OpenWrtData) -> OpenWrtUpdateEntity:
    entry = MagicMock()
    entry.entry_id = "test_entry_id"
    entry.options = {"auto_backup": False}
    entry.data = {"host": "192.0.2.1", "connection_type": "ssh"}

    coordinator = MagicMock(spec=OpenWrtDataCoordinator)
    coordinator.hass = hass
    coordinator.config_entry = entry
    coordinator.client = AsyncMock()
    coordinator.router_id = "00:00:5e:00:53:01"
    coordinator.name = "router-a"
    coordinator.data = data

    entity = OpenWrtUpdateEntity(coordinator, entry)
    entity.hass = hass
    return entity


# --- Official (stock) image checksum ---


def _profiles_coordinator(hass: HomeAssistant, profiles_json: dict):
    entry = MagicMock()
    entry.entry_id = "test_entry_id"
    entry.options = {"update_interval": 30}
    entry.data = {"host": "192.0.2.1"}
    coordinator = OpenWrtDataCoordinator(hass, entry, AsyncMock())

    mock_resp = MagicMock()
    mock_resp.status = 200
    mock_resp.json = AsyncMock(return_value=profiles_json)
    mock_session = MagicMock(spec=aiohttp.ClientSession)
    mock_session.get.return_value.__aenter__.return_value = mock_resp
    return coordinator, mock_session


# --- Detached install (ubus, LuCI RPC, SSH) ---


def _rpc_clients() -> list:
    """A ubus, a LuCI RPC and an SSH client, each with its own connection error."""
    from custom_components.openwrt.api.luci_rpc import LuciRpcClient
    from custom_components.openwrt.api.luci_rpc.exceptions import (
        LuciRpcConnectionError,
    )
    from custom_components.openwrt.api.ssh import SshClient, SshConnectionError
    from custom_components.openwrt.api.ubus import UbusClient
    from custom_components.openwrt.api.ubus.exceptions import UbusConnectionError

    kwargs = {"host": "192.0.2.1", "username": "root", "password": "pwd"}
    return [
        (UbusClient(MagicMock(), MagicMock(), **kwargs), UbusConnectionError),
        (LuciRpcClient(MagicMock(), MagicMock(), **kwargs), LuciRpcConnectionError),
        (SshClient(MagicMock(), MagicMock(), **kwargs), SshConnectionError),
    ]


@pytest.fixture
def fast_polls():
    """Poll without waiting."""
    with patch.object(firmware_install, "FIRMWARE_POLL_INTERVAL", 0):
        yield


def base_ubus_error(message: str) -> Exception:
    """A UbusError as _call raises it."""
    from custom_components.openwrt.api.ubus.exceptions import UbusError

    return UbusError(message)


# --- Attended Sysupgrade (ASU) detection and the stock-image fallback ---

ASU = "https://sysupgrade.openwrt.org"


def _asu_coordinator(hass: HomeAssistant) -> OpenWrtDataCoordinator:
    entry = MagicMock()
    entry.entry_id = "test_entry_id"
    entry.options = {"update_interval": 30}
    entry.data = {"host": "192.0.2.1"}
    return OpenWrtDataCoordinator(hass, entry, AsyncMock())


def _release_router_data() -> OpenWrtData:
    data = OpenWrtData()
    data.device_info.target = "ath79/generic"
    data.device_info.board_name = "tplink,archer-c7-v2"
    data.device_info.release_distribution = "OpenWrt"
    data.device_info.release_version = "24.10.2"
    data.firmware_current_version = "24.10.2"
    data.firmware_latest_version = "24.10.8"
    data.firmware_upgradable = True
    return data


def _overview(targets_2410: dict | None = None, targets_2512: dict | None = None):
    return {
        "latest": ["25.12.6", "24.10.8"],
        "branches": {
            "25.12": {
                "path": "releases/{version}",
                "enabled": True,
                "versions": ["25.12.6", "25.12.5"],
                "name": "25.12",
                "targets": targets_2512 or {},
            },
            "24.10": {
                "path": "releases/{version}",
                "enabled": True,
                "versions": ["24.10.8", "24.10.2"],
                "name": "24.10",
                "targets": (
                    targets_2410
                    if targets_2410 is not None
                    else {"ath79/generic": "mips_24kc"}
                ),
            },
        },
    }


def _fake_fetch(responses: dict[str, tuple[int, object]]):
    calls: list[str] = []

    async def _fetch(_session, url):
        calls.append(url)
        return responses.get(url, (404, None))

    return _fetch, calls


def _entity(hass: HomeAssistant, data: OpenWrtData, conn: str = "ssh"):
    entry = MagicMock()
    entry.entry_id = "test_entry_id"
    entry.options = {"auto_backup": False}
    entry.data = {"host": "192.0.2.1", "connection_type": conn}

    coordinator = MagicMock(spec=OpenWrtDataCoordinator)
    coordinator.hass = hass
    coordinator.config_entry = entry
    coordinator.client = AsyncMock()
    coordinator.router_id = "00:00:5e:00:53:01"
    coordinator.name = "router"
    coordinator.data = data
    coordinator.async_get_non_default_packages = AsyncMock(return_value=[])

    entity = OpenWrtUpdateEntity(coordinator, entry)
    entity.hass = hass
    return entity, coordinator


def _stock_url_data() -> OpenWrtData:
    data = _release_router_data()
    data.firmware_install_url = (
        "https://downloads.openwrt.org/releases/24.10.8/targets/ath79/generic/"
        "openwrt-24.10.8-ath79-generic-tplink_archer-c7-v2-squashfs-sysupgrade.bin"
    )
    return data


# --- Firmware state after an upgrade ---


def _upgrade_coordinator(hass_time: float = 1000.0):
    from custom_components.openwrt.api.base import DeviceInfo

    hass = MagicMock()
    hass.loop.time.return_value = hass_time
    entry = MagicMock()
    entry.entry_id = "test_entry_id"
    entry.options = {"update_interval": 30}
    entry.data = {"host": "192.0.2.1"}
    coordinator = OpenWrtDataCoordinator(hass, entry, AsyncMock())

    data = OpenWrtData()
    data.device_info = DeviceInfo(
        release_version="25.12.5",
        release_revision="r33051-f5dae5ece4",
        firmware_version="25.12.5 (r33051-f5dae5ece4)",
        target="qualcommax/ipq807x",
        board_name="vendor,board",
    )
    data.system_resources.uptime = 50000
    coordinator.data = data
    return coordinator, entry, data


@pytest.mark.asyncio
async def test_custom_checksum_matches_exact_file_name(hass: HomeAssistant) -> None:
    """The checksum is taken from the line for exactly this file name."""
    entry = MagicMock()
    entry.entry_id = "test_entry_id"
    entry.options = {"update_interval": 30}
    entry.data = {"host": "192.0.2.1"}
    coordinator = OpenWrtDataCoordinator(hass, entry, AsyncMock())

    mock_resp = MagicMock()
    mock_resp.status = 200
    mock_resp.text = AsyncMock(
        return_value=(
            f"{'11' * 32}  fw-sysupgrade.bin.sig\n"
            f"{'22' * 32}  other-fw-sysupgrade.bin\n"
            f"{'33' * 32} *fw-sysupgrade.bin\n"
        )
    )
    mock_session = MagicMock(spec=aiohttp.ClientSession)
    mock_session.get.return_value.__aenter__.return_value = mock_resp

    data = OpenWrtData()
    await coordinator._fetch_custom_checksum(
        data, "https://example.com/sha256sums", "fw-sysupgrade.bin", mock_session
    )
    assert data.firmware_checksum == "33" * 32


@pytest.mark.asyncio
async def test_custom_checksum_cleared_when_the_image_url_changes(
    hass: HomeAssistant,
) -> None:
    """A new release without a matching checksum line drops the old checksum."""
    entry = MagicMock()
    entry.entry_id = "test_entry_id"
    entry.options = {"update_interval": 30}
    entry.data = {"host": "192.0.2.1"}
    coordinator = OpenWrtDataCoordinator(hass, entry, AsyncMock())
    coordinator._build_sysupgrade_pattern = MagicMock(return_value=r"fw-.*\.bin")

    mock_resp = MagicMock()
    mock_resp.status = 200
    mock_resp.text = AsyncMock(return_value=f"{'44' * 32}  some-other-file.bin\n")
    mock_session = MagicMock(spec=aiohttp.ClientSession)
    mock_session.get.return_value.__aenter__.return_value = mock_resp

    def release(name: str) -> dict:
        return {
            "assets": [
                {"name": name, "browser_download_url": f"https://example.com/{name}"},
                {
                    "name": "sha256sums",
                    "browser_download_url": "https://example.com/sha256sums",
                },
            ]
        }

    data = OpenWrtData()
    data.firmware_install_url = "https://example.com/fw-1.bin"
    data.firmware_checksum = "33" * 32

    # Same image: the checksum fetched for it earlier stays.
    await coordinator._process_custom_release_assets(
        data, release("fw-1.bin"), mock_session
    )
    assert data.firmware_checksum == "33" * 32

    # New image, no line for it in sha256sums: no stale checksum.
    await coordinator._process_custom_release_assets(
        data, release("fw-2.bin"), mock_session
    )
    assert data.firmware_install_url == "https://example.com/fw-2.bin"
    assert data.firmware_checksum == ""


@pytest.mark.asyncio
async def test_asu_poll_returns_sysupgrade_image_and_sha256(
    hass: HomeAssistant,
) -> None:
    """The sysupgrade image is picked by type, never the first image."""
    from custom_components.openwrt.helpers.asu import AsuClient

    client = AsuClient(hass, "https://asu.example.com/")
    images = [
        {"name": "fw-initramfs-kernel.bin", "type": "kernel", "sha256": "11" * 32},
        {"name": "fw-squashfs-factory.bin", "type": "factory", "sha256": "22" * 32},
        {
            "name": "fw-squashfs-sysupgrade.bin",
            "type": "sysupgrade",
            "filesystem": "squashfs",
            "sha256": SHA,
        },
    ]
    with patch.object(client, "_request", AsyncMock(return_value=_asu_done(images))):
        image = await client.poll_build_status("f00d")

    assert image.url == "https://asu.example.com/store/f00d/fw-squashfs-sysupgrade.bin"
    assert image.sha256 == SHA


@pytest.mark.asyncio
async def test_asu_poll_prefers_squashfs_sysupgrade(hass: HomeAssistant) -> None:
    """With several sysupgrade filesystems, squashfs wins."""
    from custom_components.openwrt.helpers.asu import AsuClient

    client = AsuClient(hass)
    images = [
        {
            "name": "fw-ext4-sysupgrade.img.gz",
            "type": "sysupgrade",
            "filesystem": "ext4",
            "sha256": "33" * 32,
        },
        {
            "name": "fw-squashfs-sysupgrade.img.gz",
            "type": "sysupgrade",
            "filesystem": "squashfs",
            "sha256": SHA,
        },
    ]
    with patch.object(client, "_request", AsyncMock(return_value=_asu_done(images))):
        image = await client.poll_build_status("f00d")
    assert image.url.endswith("fw-squashfs-sysupgrade.img.gz")
    assert image.sha256 == SHA


@pytest.mark.parametrize(
    "images",
    [
        # Only a factory image (previously flashed as the fallback).
        [{"name": "fw-squashfs-factory.bin", "type": "factory", "sha256": SHA}],
        # Combined (x86) images are only taken on targets that use them.
        [{"name": "fw-combined-efi.img.gz", "type": "combined-efi", "sha256": SHA}],
        # A sysupgrade image without a usable checksum.
        [{"name": "fw-sysupgrade.bin", "type": "sysupgrade"}],
        [{"name": "fw-sysupgrade.bin", "type": "sysupgrade", "sha256": "abc"}],
        [],
    ],
)
@pytest.mark.asyncio
async def test_asu_poll_refuses_without_verified_sysupgrade_image(
    hass: HomeAssistant, images: list[dict]
) -> None:
    """No sysupgrade image, or no sha256 for it, is an error, not a guess."""
    from custom_components.openwrt.helpers.asu import AsuClient, AsuClientError

    client = AsuClient(hass)
    with (
        patch.object(client, "_request", AsyncMock(return_value=_asu_done(images))),
        pytest.raises(AsuClientError),
    ):
        await client.poll_build_status("f00d")
