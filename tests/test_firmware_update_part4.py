"""Tests for firmware update backup failure and URL resolution."""

import logging
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock, MagicMock, patch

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
async def test_asu_poll_waits_through_the_queue(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """A queued build is polled until it is done; info logs mark each new state."""
    from custom_components.openwrt.helpers.asu import AsuClient

    client = AsuClient(hass)
    images = [{"name": "fw-sysupgrade.bin", "type": "sysupgrade", "sha256": SHA}]
    responses = [
        {"status": 202, "detail": "queued", "queue_position": 7},
        {"status": 202, "detail": "queued", "queue_position": 3},
        {"status": 202, "detail": "started"},
        _asu_done(images),
    ]
    with (
        patch.object(client, "_request", AsyncMock(side_effect=responses)),
        caplog.at_level(logging.DEBUG),
    ):
        image = await client.poll_build_status("f00d", step=0)

    assert image.sha256 == SHA
    info = [r.getMessage() for r in caplog.records if r.levelno == logging.INFO]
    assert any("queued (queue position 7)" in m for m in info)
    assert not any("queue position 3" in m for m in info)
    assert any("started" in m for m in info)
    assert "queued (queue position 3)" in caplog.text


@pytest.mark.asyncio
async def test_asu_poll_outlasts_the_old_ten_minute_limit(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """With the default timeout, a build still queued after 3500 s is polled on."""
    from custom_components.openwrt.helpers import asu
    from custom_components.openwrt.helpers.asu import AsuClient

    now = 0.0

    async def sleep(seconds: float) -> None:
        nonlocal now
        now += seconds

    async def request(method: str, path: str, payload: dict | None = None) -> dict:
        if now < 3500:
            return {"status": 202, "detail": "queued", "queue_position": 41}
        images = [{"name": "fw-sysupgrade.bin", "type": "sysupgrade", "sha256": SHA}]
        return _asu_done(images)

    clock = SimpleNamespace(
        get_running_loop=lambda: SimpleNamespace(time=lambda: now), sleep=sleep
    )
    client = AsuClient(hass)
    with (
        patch.object(asu, "asyncio", clock),
        patch.object(client, "_request", request),
        caplog.at_level(logging.INFO),
    ):
        image = await client.poll_build_status("f00d")

    assert image.sha256 == SHA
    assert caplog.text.count("queued (queue position 41)") == 1


@pytest.mark.asyncio
async def test_asu_poll_timeout_names_the_last_status(hass: HomeAssistant) -> None:
    """The timeout says where the build stood and that installing again resumes it."""
    from custom_components.openwrt.helpers.asu import AsuClient, AsuClientError

    client = AsuClient(hass)
    queued = {"status": 202, "detail": "queued", "queue_position": 41}
    with (
        patch.object(client, "_request", AsyncMock(return_value=queued)),
        pytest.raises(
            AsuClientError, match=r"queued \(queue position 41\).*installing again"
        ),
    ):
        await client.poll_build_status("f00d", timeout=0.05, step=0.01)


@pytest.mark.asyncio
async def test_asu_install_passes_image_sha256(hass: HomeAssistant) -> None:
    """The ASU image is flashed with the checksum the ASU server published."""
    from custom_components.openwrt.helpers.asu import AsuImage

    data = OpenWrtData()
    data.asu_status = "available"
    data.asu_supported = True
    data.asu_update_available = True
    data.firmware_latest_version = "25.12.6"
    entity = _install_entity(hass, data)
    entity.coordinator.client.get_user_installed_packages = AsyncMock(
        return_value=["base-files"]
    )

    url = "https://asu.example.com/store/f00d/fw-squashfs-sysupgrade.bin"
    with patch("custom_components.openwrt.update_install.AsuClient") as asu_cls:
        asu_cls.return_value.request_build = AsyncMock(return_value="f00d")
        asu_cls.return_value.poll_build_status = AsyncMock(
            return_value=AsuImage(url=url, sha256=SHA)
        )
        await entity.async_install(version=None, backup=False)

    entity.coordinator.async_set_rebooting.assert_called_once_with(ANY)
    entity.coordinator.client.install_firmware.assert_awaited_once_with(
        url, keep_settings=True, force=False, sha256=SHA
    )


@pytest.mark.asyncio
async def test_stable_release_carries_profiles_sha256(hass: HomeAssistant) -> None:
    """The stable image's sha256 comes from profiles.json with its URL."""
    coordinator, session = _profiles_coordinator(
        hass,
        {
            "profiles": {
                "vendor_router-a": {
                    "images": [
                        {
                            "name": "fw-factory.bin",
                            "type": "factory",
                            "sha256": "11" * 32,
                        },
                        {
                            "name": "fw-sysupgrade.bin",
                            "type": "sysupgrade",
                            "sha256": SHA,
                        },
                    ]
                }
            }
        },
    )
    data = OpenWrtData()
    data.device_info.target = "ramips/mt7621"
    data.device_info.board_name = "vendor,router-a"

    await coordinator._async_set_stable_release_urls(data, "25.12.6", session)

    assert data.firmware_install_url.endswith("/fw-sysupgrade.bin")
    assert data.firmware_checksum == SHA


@pytest.mark.asyncio
async def test_stable_release_guessed_url_has_no_checksum(hass: HomeAssistant) -> None:
    """The guessed fallback URL never inherits a checksum from elsewhere."""
    coordinator, session = _profiles_coordinator(hass, {"profiles": {}})
    data = OpenWrtData()
    data.device_info.target = "ramips/mt7621"
    data.device_info.board_name = "vendor,router-a"
    data.firmware_checksum = "44" * 32

    await coordinator._async_set_stable_release_urls(data, "25.12.6", session)

    assert data.firmware_install_url.endswith("-squashfs-sysupgrade.bin")
    assert data.firmware_checksum == ""
