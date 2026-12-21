"""Tests for firmware update backup failure and URL resolution."""

from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from custom_components.openwrt.api import firmware_install
from custom_components.openwrt.api.firmware_install import (
    FIRMWARE_FLASHING,
    FIRMWARE_JOB_CANCELLED,
    FIRMWARE_JOB_EXIT,
    FIRMWARE_JOB_MISSING,
    FIRMWARE_JOB_RUNNING,
    FIRMWARE_JOB_STARTED,
    FIRMWARE_JOB_TOO_LATE,
    FirmwareInstallError,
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
async def test_snapshot_carries_profiles_sha256(hass: HomeAssistant) -> None:
    """The snapshot image's sha256 comes from profiles.json with its URL."""
    coordinator, session = _profiles_coordinator(
        hass,
        {
            "version_code": "r2-bbbb",
            "profiles": {
                "vendor_router_a": {
                    "images": [
                        {
                            "name": "fw-sysupgrade.bin",
                            "type": "sysupgrade",
                            "sha256": SHA,
                        }
                    ]
                }
            },
        },
    )
    data = OpenWrtData()
    data.device_info.target = "ramips/mt7621"
    data.device_info.board_name = "vendor,router-a"
    data.device_info.release_version = "SNAPSHOT"
    data.firmware_current_version = "SNAPSHOT (r1-aaaa)"

    await coordinator._check_snapshot_update(data, session)

    assert data.firmware_install_url.endswith("/fw-sysupgrade.bin")
    assert data.firmware_checksum == SHA


@pytest.mark.asyncio
async def test_stock_install_passes_checksum(hass: HomeAssistant) -> None:
    """An official image is flashed with its profiles.json checksum."""
    data = OpenWrtData()
    data.firmware_install_url = "https://downloads.example.com/fw-sysupgrade.bin"
    data.firmware_checksum = SHA
    data.asu_status = "unsupported"
    entity = _install_entity(hass, data)
    entity.coordinator.async_get_non_default_packages = AsyncMock(return_value=[])
    hass.loop.time = MagicMock(return_value=100.0)

    async def install(*_args, **_kwargs) -> None:
        # Download and sysupgrade take a while; the router may be back already
        hass.loop.time.return_value = 400.0

    entity.coordinator.client.install_firmware.side_effect = install

    await entity.async_install(version=None, backup=False)

    entity.coordinator.client.install_firmware.assert_awaited_once_with(
        "https://downloads.example.com/fw-sysupgrade.bin",
        keep_settings=True,
        force=False,
        sha256=SHA,
    )
    # The reboot is counted from before the install, not from its return
    entity.coordinator.async_set_rebooting.assert_called_once_with(100.0)


@pytest.mark.asyncio
async def test_failed_install_does_not_enter_reboot_state(hass: HomeAssistant) -> None:
    """An install that did not start sysupgrade leaves polling as it was."""
    data = OpenWrtData()
    data.firmware_install_url = "https://downloads.example.com/fw-sysupgrade.bin"
    data.firmware_checksum = SHA
    data.asu_status = "unsupported"
    entity = _install_entity(hass, data)
    entity.coordinator.async_get_non_default_packages = AsyncMock(return_value=[])
    entity.coordinator.in_reboot_installation = False
    entity.coordinator.client.install_firmware.side_effect = FirmwareInstallError(
        "download failed"
    )

    with pytest.raises(HomeAssistantError, match="download failed"):
        await entity.async_install(version=None, backup=False)

    entity.coordinator.async_set_rebooting.assert_not_called()
    assert entity.coordinator.in_reboot_installation is False


@pytest.mark.asyncio
@pytest.mark.parametrize("index", [0, 1, 2], ids=["ubus", "luci_rpc", "ssh"])
async def test_rpc_install_survives_long_download(index: int, fast_polls) -> None:
    """A download that outlasts any server timeout is polled, not cut off or re-run."""
    client, conn_error = _rpc_clients()[index]
    router = _FakeJobRouter(
        ["Downloading"] * 50
        + [f"Downloading\nDownload completed\n{FIRMWARE_FLASHING}", conn_error("gone")]
    )
    with patch.object(client, "_firmware_exec", router):
        await client.install_firmware("https://example.com/fw.bin", sha256=SHA)

    assert len(router.launches) == 1
    assert router.poll_count == 52
    assert router.cancels == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("index", [0, 1, 2], ids=["ubus", "luci_rpc", "ssh"])
async def test_rpc_install_timeout_cancels_and_raises(index: int, fast_polls) -> None:
    """A download still running at the deadline is cancelled and reported."""
    client, _ = _rpc_clients()[index]
    router = _FakeJobRouter(["Downloading"])
    with (
        patch.object(client, "_firmware_exec", router),
        patch.object(firmware_install, "FIRMWARE_JOB_TIMEOUT", 0.05),
        pytest.raises(
            firmware_install.FirmwareInstallError, match="sysupgrade will not run"
        ),
    ):
        await client.install_firmware("https://example.com/fw.bin", sha256=SHA)

    assert len(router.launches) == 1
    assert router.cancels == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("index", [0, 1, 2], ids=["ubus", "luci_rpc", "ssh"])
async def test_rpc_install_lost_contact_before_flash_is_unknown(
    index: int, fast_polls
) -> None:
    """Losing the router before sysupgrade starts is an error, never a reboot."""
    client, conn_error = _rpc_clients()[index]
    router = _FakeJobRouter(
        ["Downloading", conn_error("Cannot connect")],
        cancel=conn_error("Cannot connect"),
    )
    with (
        patch.object(client, "_firmware_exec", router),
        patch.object(firmware_install, "FIRMWARE_JOB_TIMEOUT", 0.05),
        pytest.raises(
            firmware_install.FirmwareInstallError, match="unknown whether sysupgrade"
        ),
    ):
        await client.install_firmware("https://example.com/fw.bin", sha256=SHA)
    assert len(router.launches) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("index", [0, 1, 2], ids=["ubus", "luci_rpc", "ssh"])
async def test_rpc_install_router_restart_before_flash_is_an_error(
    index: int, fast_polls
) -> None:
    """A job that vanished before sysupgrade started is not reported as success."""
    client, conn_error = _rpc_clients()[index]
    router = _FakeJobRouter(["Downloading", conn_error("reset"), FIRMWARE_JOB_MISSING])
    with (
        patch.object(client, "_firmware_exec", router),
        pytest.raises(firmware_install.FirmwareInstallError, match="restarted"),
    ):
        await client.install_firmware("https://example.com/fw.bin", sha256=SHA)


@pytest.mark.asyncio
@pytest.mark.parametrize("index", [0, 1, 2], ids=["ubus", "luci_rpc", "ssh"])
async def test_rpc_install_reports_sysupgrade_refusal(index: int, fast_polls) -> None:
    """sysupgrade rejecting the image surfaces its message and exit code."""
    client, _ = _rpc_clients()[index]
    router = _FakeJobRouter(
        [f"{FIRMWARE_FLASHING}\nImage check failed.\n{FIRMWARE_JOB_EXIT}1"]
    )
    with (
        patch.object(client, "_firmware_exec", router),
        pytest.raises(
            firmware_install.FirmwareInstallError, match="exit code 1.*Image check"
        ),
    ):
        await client.install_firmware("https://example.com/fw.bin", sha256=SHA)
