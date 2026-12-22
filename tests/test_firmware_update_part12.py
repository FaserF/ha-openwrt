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

APK_NAMES = [
    "base-files",
    "kmod-ath11k",
    "ath11k-firmware-ipq8074",
    "libnghttp2-14",
    "libustream-mbedtls20201210",
    "tailscale",
]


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
async def test_device_info_refreshed_after_install_reconnect() -> None:
    """The first successful poll after an install refreshes device info once."""
    coordinator, _entry, data = _upgrade_coordinator()
    coordinator._device_info_refresh_pending = True
    coordinator.client.async_refresh_device_info = AsyncMock(
        return_value=data.device_info
    )

    await coordinator._async_refresh_device_info_after_reboot(data)
    await coordinator._async_refresh_device_info_after_reboot(data)
    coordinator.client.async_refresh_device_info.assert_awaited_once()


@pytest.mark.asyncio
async def test_failed_device_info_refresh_is_retried() -> None:
    """A refresh that fails while the router comes back is retried next poll."""
    coordinator, _entry, data = _upgrade_coordinator()
    coordinator._device_info_refresh_pending = True
    coordinator.client.async_refresh_device_info = AsyncMock(
        side_effect=[TimeoutError("ubus not ready"), data.device_info]
    )

    await coordinator._async_refresh_device_info_after_reboot(data)
    assert coordinator._device_info_refresh_pending is True
    await coordinator._async_refresh_device_info_after_reboot(data)
    assert coordinator._device_info_refresh_pending is False
    await coordinator._async_refresh_device_info_after_reboot(data)
    assert coordinator.client.async_refresh_device_info.await_count == 2


@pytest.mark.asyncio
async def test_client_refresh_device_info_updates_cache_and_forces_slow_poll() -> None:
    """The client re-reads device info and makes the next poll a slow poll."""
    from custom_components.openwrt.api.base import DeviceInfo
    from custom_components.openwrt.api.ssh import SshClient

    client = SshClient(
        MagicMock(), MagicMock(), host="192.0.2.1", username="root", password="pwd"
    )
    client._last_slow_poll_time = 12345.0
    info = DeviceInfo(release_revision="r2")
    with patch.object(client, "get_device_info", AsyncMock(return_value=info)):
        assert await client.async_refresh_device_info() is info
    assert client._cached_device_info is info
    assert client._last_slow_poll_time == 0.0


@pytest.mark.asyncio
async def test_latest_version_unknown_before_first_firmware_check() -> None:
    """Keep latest_version as None before the first remote check to preserve skipped_version."""
    coordinator, entry, data = _upgrade_coordinator(hass_time=30_000.0)
    coordinator._async_sync_firmware_state(data)
    coordinator._firmware_checked = False
    data.firmware_upgradable = False
    data.firmware_latest_version = None

    entity = OpenWrtUpdateEntity(coordinator, entry)
    assert entity.installed_version == "25.12.5 (r33051-f5dae5ece4)"
    assert entity.latest_version is None

    # Once the first remote check completes up-to-date, latest_version resolves
    # to installed_version.
    coordinator._firmware_checked = True
    data.firmware_latest_version = "25.12.5"
    assert entity.latest_version == entity.installed_version
    assert entity.latest_version == "25.12.5 (r33051-f5dae5ece4)"


@pytest.mark.asyncio
async def test_firmware_checked_flag_set_only_on_complete_check() -> None:
    """_firmware_checked stays False after failed/empty OpenWrt check and becomes True once resolved."""
    coordinator, entry, data = _upgrade_coordinator(hass_time=30_000.0)
    coordinator._firmware_checked = False
    coordinator._last_firmware_check = 0.0
    coordinator.client.get_all_data = AsyncMock(return_value=data)
    coordinator._async_filter_and_track_devices = AsyncMock()
    coordinator._store.async_save = AsyncMock()
    entity = OpenWrtUpdateEntity(coordinator, entry)

    async def _failed_check(target_data: object) -> None:
        return None

    with patch.object(coordinator, "_check_firmware_update", side_effect=_failed_check):
        await coordinator._async_update_data()

    assert coordinator._firmware_checked is False
    assert entity.latest_version is None

    coordinator.hass.loop.time.return_value = 60_000.0
    coordinator._last_firmware_check = 0.0

    async def _uptodate_check(target_data: object) -> None:
        target_data.firmware_latest_version = "25.12.5"  # type: ignore[attr-defined]
        target_data.firmware_upgradable = False  # type: ignore[attr-defined]

    with patch.object(
        coordinator, "_check_firmware_update", side_effect=_uptodate_check
    ):
        await coordinator._async_update_data()

    assert coordinator._firmware_checked is True
    assert entity.latest_version == entity.installed_version
    assert entity.latest_version == "25.12.5 (r33051-f5dae5ece4)"


@pytest.mark.asyncio
async def test_latest_version_upgradable_after_first_check() -> None:
    """Once the first remote check finds an update, latest_version exposes it."""
    coordinator, entry, data = _upgrade_coordinator(hass_time=30_000.0)
    coordinator._firmware_checked = False
    coordinator._last_firmware_check = 0.0
    coordinator.client.get_all_data = AsyncMock(return_value=data)
    coordinator._async_filter_and_track_devices = AsyncMock()
    coordinator._store.async_save = AsyncMock()
    entity = OpenWrtUpdateEntity(coordinator, entry)

    async def _upgrade_check(target_data: object) -> None:
        target_data.firmware_latest_version = "25.12.6"  # type: ignore[attr-defined]
        target_data.firmware_upgradable = True  # type: ignore[attr-defined]

    with patch.object(
        coordinator, "_check_firmware_update", side_effect=_upgrade_check
    ):
        await coordinator._async_update_data()

    assert coordinator._firmware_checked is True
    assert entity.latest_version == "25.12.6"


@pytest.mark.asyncio
async def test_asu_build_falls_back_when_user_packages_lack_base_files(
    hass: HomeAssistant,
) -> None:
    """If opkg user-installed packages omit base-files, fall back to full list."""
    data = _release_router_data()
    data.asu_status = "available"
    data.asu_supported = True
    data.asu_update_available = True
    entity, coordinator = _entity(hass, data)
    coordinator._get_target = MagicMock(side_effect=lambda t: t)
    coordinator.client.get_user_installed_packages = AsyncMock(
        return_value=["luci-app-attendedsysupgrade", "htop"]
    )
    coordinator.client.get_installed_packages = AsyncMock(return_value=APK_NAMES)

    asu_instance = MagicMock()
    asu_instance.request_build = AsyncMock(side_effect=RuntimeError("stop here"))
    with (
        patch(
            "custom_components.openwrt.update_install.AsuClient",
            return_value=asu_instance,
        ),
        pytest.raises(HomeAssistantError),
    ):
        await entity.async_install(version=None, backup=False)

    coordinator.client.get_installed_packages.assert_awaited_once()
    assert asu_instance.request_build.call_args.kwargs["packages"] == APK_NAMES
