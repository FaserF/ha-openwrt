"""Tests for firmware update backup failure and URL resolution."""

from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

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
async def test_asu_install_refused_without_package_list(hass: HomeAssistant) -> None:
    """An ASU build with an empty package list would be a stock image: refuse."""
    data = _release_router_data()
    data.asu_status = "available"
    data.asu_supported = True
    data.asu_update_available = True
    entity, coordinator = _entity(hass, data)
    coordinator.client.get_user_installed_packages = AsyncMock(return_value=None)
    coordinator.client.get_installed_packages = AsyncMock(return_value=[])

    with (
        patch("custom_components.openwrt.update_install.AsuClient") as mock_asu,
        pytest.raises(HomeAssistantError, match="installed packages"),
    ):
        await entity.async_install(version=None, backup=False)
    mock_asu.assert_not_called()
    coordinator.client.install_firmware.assert_not_called()


X86_IMAGES = [
    {"name": "fw-kernel.bin", "type": "kernel", "sha256": SHA},
    {
        "name": "fw-ext4-rootfs.img.gz",
        "type": "rootfs",
        "filesystem": "ext4",
        "sha256": SHA,
    },
    {
        "name": "fw-ext4-combined.img.gz",
        "type": "combined",
        "filesystem": "ext4",
        "sha256": SHA,
    },
    {
        "name": "fw-squashfs-combined.img.gz",
        "type": "combined",
        "filesystem": "squashfs",
        "sha256": SHA,
    },
    {
        "name": "fw-ext4-combined-efi.img.gz",
        "type": "combined-efi",
        "filesystem": "ext4",
        "sha256": SHA,
    },
    {
        "name": "fw-squashfs-combined-efi.img.gz",
        "type": "combined-efi",
        "filesystem": "squashfs",
        "sha256": SHA,
    },
]


@pytest.mark.parametrize(
    ("target", "efi", "rootfs", "expected"),
    [
        ("x86/64", True, "ext4", "fw-ext4-combined-efi.img.gz"),
        ("x86/64", True, "", "fw-squashfs-combined-efi.img.gz"),
        ("x86/64", False, "squashfs", "fw-squashfs-combined.img.gz"),
        ("x86/64", False, "ext4", "fw-ext4-combined.img.gz"),
        ("armsr/armv8", True, "squashfs", "fw-squashfs-combined-efi.img.gz"),
    ],
)
def test_combined_image_follows_boot_mode_and_rootfs(
    target: str, efi: bool, rootfs: str, expected: str
) -> None:
    """x86-style targets flash the combined image for their boot mode and filesystem."""
    from custom_components.openwrt.helpers.asu import (
        select_sysupgrade_image,
        sysupgrade_image_types,
    )

    image = select_sysupgrade_image(
        X86_IMAGES, sysupgrade_image_types(target, efi), rootfs
    )
    assert image["name"] == expected


def test_other_targets_take_only_sysupgrade_images() -> None:
    """Elsewhere a combined image is never chosen, and a sysupgrade one keeps the router's filesystem."""
    from custom_components.openwrt.helpers.asu import (
        AsuClientError,
        select_sysupgrade_image,
        sysupgrade_image_types,
    )

    assert sysupgrade_image_types("qualcommax/ipq807x", efi=True) == ("sysupgrade",)
    with pytest.raises(AsuClientError):
        select_sysupgrade_image(
            X86_IMAGES, sysupgrade_image_types("ath79/generic", False)
        )
    images = [
        {
            "name": "fw-squashfs-sysupgrade.bin",
            "type": "sysupgrade",
            "filesystem": "squashfs",
            "sha256": SHA,
        },
        {
            "name": "fw-ext4-sysupgrade.bin",
            "type": "sysupgrade",
            "filesystem": "ext4",
            "sha256": SHA,
        },
    ]
    assert select_sysupgrade_image(images)["name"] == "fw-squashfs-sysupgrade.bin"
    assert (
        select_sysupgrade_image(images, rootfs_type="ext4")["name"]
        == "fw-ext4-sysupgrade.bin"
    )


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        ("__OPENWRT_HA_EFI__\n__OPENWRT_HA_ROOTFS__ext4\n", (True, "ext4")),
        ("__OPENWRT_HA_ROOTFS__squashfs\n", (False, "squashfs")),
        ("__OPENWRT_HA_ROOTFS__\n", (False, "")),
        ("", (False, "")),
        (RuntimeError("no route"), (False, "")),
    ],
)
@pytest.mark.asyncio
async def test_router_boot_info_parsing(
    hass: HomeAssistant, output: str | Exception, expected: tuple[bool, str]
) -> None:
    """Boot mode and root filesystem come from one command; unknown means legacy/default."""
    entity, coordinator = _entity(hass, _release_router_data())
    if isinstance(output, Exception):
        coordinator.client.execute_command = AsyncMock(side_effect=output)
    else:
        coordinator.client.execute_command = AsyncMock(return_value=output)
    assert await entity._async_router_boot_info() == expected


@pytest.mark.asyncio
async def test_asu_install_on_x86_asks_for_the_matching_combined_image(
    hass: HomeAssistant,
) -> None:
    """The ASU install passes the boot mode's image type and the router's filesystem."""
    from custom_components.openwrt.helpers.asu import AsuImage

    data = _release_router_data()
    data.device_info.target = "x86/64"
    data.asu_status = "available"
    data.asu_supported = True
    data.asu_update_available = True
    data.asu_target_version = "24.10.8"
    data.asu_profile = "generic"
    entity, coordinator = _entity(hass, data)
    coordinator._get_target = MagicMock(side_effect=lambda t: t)
    coordinator.client.get_user_installed_packages = AsyncMock(
        return_value=["base-files"]
    )
    coordinator.client.execute_command = AsyncMock(
        return_value="__OPENWRT_HA_EFI__\n__OPENWRT_HA_ROOTFS__ext4\n"
    )

    asu_instance = MagicMock()
    asu_instance.request_build = AsyncMock(return_value="hash")
    asu_instance.poll_build_status = AsyncMock(
        return_value=AsuImage(url=f"{ASU}/store/x/img.gz", sha256=SHA)
    )
    with patch(
        "custom_components.openwrt.update_install.AsuClient", return_value=asu_instance
    ):
        await entity.async_install(version=None, backup=False)

    kwargs = asu_instance.poll_build_status.call_args.kwargs
    assert kwargs["image_types"] == ("sysupgrade", "combined-efi")
    assert kwargs["rootfs_type"] == "ext4"
