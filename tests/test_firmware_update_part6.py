"""Tests for firmware update backup failure and URL resolution."""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import pytest
from homeassistant.core import HomeAssistant

from custom_components.openwrt.api import firmware_install
from custom_components.openwrt.api.firmware_install import (
    FIRMWARE_FLASHING,
    FIRMWARE_JOB_BUSY,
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
@pytest.mark.parametrize("index", [0, 1, 2], ids=["ubus", "luci_rpc", "ssh"])
async def test_rpc_install_refuses_while_another_runs(index: int, fast_polls) -> None:
    """A second install while one is running on the router is refused."""
    client, _ = _rpc_clients()[index]
    router = _FakeJobRouter([], launch=FIRMWARE_JOB_BUSY)
    with (
        patch.object(client, "_firmware_exec", router),
        pytest.raises(
            firmware_install.FirmwareInstallError, match="already|still running"
        ),
    ):
        await client.install_firmware("https://example.com/fw.bin", sha256=SHA)
    assert router.poll_count == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("index", [0, 1, 2], ids=["ubus", "luci_rpc", "ssh"])
async def test_rpc_install_too_late_to_cancel_follows_the_flash(
    index: int, fast_polls
) -> None:
    """If sysupgrade passed the gate first, the install watches it to the reboot."""
    client, conn_error = _rpc_clients()[index]
    # Polls show the download until the deadline; then the router goes down.
    router = _FakeJobRouter(
        ["Downloading"],
        cancel=FIRMWARE_JOB_TOO_LATE,
        after_cancel=[f"{FIRMWARE_FLASHING}", conn_error("gone")],
    )
    with (
        patch.object(client, "_firmware_exec", router),
        patch.object(firmware_install, "FIRMWARE_JOB_TIMEOUT", 0.05),
    ):
        await client.install_firmware("https://example.com/fw.bin", sha256=SHA)
    assert router.cancels == 1
    assert len(router.launches) == 1


@pytest.mark.asyncio
async def test_ssh_install_releases_the_connection_lock_between_polls(
    fast_polls,
) -> None:
    """Other SSH commands run while the download is in progress."""
    from custom_components.openwrt.api.ssh import SshClient, SshConnectionError

    client = SshClient(
        MagicMock(), MagicMock(), host="192.0.2.1", username="root", password="pwd"
    )
    downloaded = asyncio.Event()
    router = _FakeJobRouter(["Downloading"])

    async def exec_locked(command: str, retry: bool = True, timeout: float = 15) -> str:
        assert client._connection_lock.locked()
        if command == "uptime":
            return "up"
        if downloaded.is_set() and "sysupgrade" not in command:
            if router.poll_count:
                raise SshConnectionError("gone")
            router.poll_count += 1
            return f"{FIRMWARE_FLASHING}\n{FIRMWARE_JOB_RUNNING}"
        return await router(command)

    with patch.object(client, "_exec_locked", side_effect=exec_locked):
        install = asyncio.create_task(
            client.install_firmware("https://example.com/fw.bin", sha256=SHA)
        )
        while router.poll_count < 3:
            await asyncio.sleep(0)
        # A regular poll gets the connection while the install is still running.
        assert await asyncio.wait_for(client._exec("uptime"), 1) == "up"
        assert not install.done()
        downloaded.set()
        router.poll_count = 0
        await install

    assert len(router.launches) == 1
    assert router.cancels == 0


def test_detached_command_is_idempotent_per_job() -> None:
    """The launch creates its job directory atomically before anything runs."""
    cmd = firmware_install.build_detached_sysupgrade_command(
        "0123456789abcdef", "https://example.com/fw.bin", sha256=SHA
    )
    job = f"{firmware_install.FIRMWARE_JOB_DIR_PREFIX}0123456789abcdef"
    assert cmd.startswith(f"if ! mkdir {job} 2>/dev/null; then")
    # The job takes the cancel gate and announces itself before sysupgrade.
    assert (
        cmd.index(f"mkdir {job}/gate")
        < cmd.index(FIRMWARE_FLASHING)
        < cmd.index("sysupgrade /tmp/firmware.bin")
    )
    assert "</dev/null &" in cmd
    with pytest.raises(firmware_install.FirmwareInstallError):
        firmware_install.build_detached_sysupgrade_command("x; reboot", "u")


@pytest.mark.asyncio
async def test_ubus_rpcd_timeout_is_not_success() -> None:
    """rpcd's exec timeout (status 7) used to read as an empty, successful run."""
    client, _ = _rpc_clients()[0]
    with (
        patch.object(
            client,
            "_call",
            AsyncMock(side_effect=base_ubus_error("Ubus call failed with code 7")),
        ) as call,
        pytest.raises(firmware_install.FirmwareInstallError, match="Could not start"),
    ):
        await client.install_firmware("https://example.com/fw.bin", sha256=SHA)
    call.assert_awaited_once()
    # execute_command still swallows it, which is why the install no longer uses it.
    with patch.object(
        client,
        "_call",
        AsyncMock(side_effect=base_ubus_error("Ubus call failed with code 7")),
    ):
        assert await client.execute_command("true") == ""


@pytest.mark.asyncio
async def test_luci_bad_gateway_is_not_success_and_not_rerun() -> None:
    """uhttpd's 502 after script_timeout used to fall through to success."""
    from custom_components.openwrt.api.luci_rpc.exceptions import LuciRpcError

    client, _ = _rpc_clients()[1]
    rpc = AsyncMock(
        side_effect=LuciRpcError("Communication error: 502, message='Bad Gateway'")
    )
    with (
        patch.object(client, "_rpc_call", rpc),
        pytest.raises(firmware_install.FirmwareInstallError, match="Could not start"),
    ):
        await client.install_firmware("https://example.com/fw.bin", sha256=SHA)
    # One sys.exec, no file.exec fallback that would run the command again.
    rpc.assert_awaited_once()
    endpoint, method, (wrapped,) = rpc.call_args[0]
    assert (endpoint, method) == ("sys", "exec")
    assert wrapped.startswith("/bin/sh -c 'if ! mkdir ")
    assert wrapped.endswith("' 2>&1")


@pytest.mark.asyncio
async def test_fetch_asu_json_status_reports_404(hass: HomeAssistant) -> None:
    """A 404 is reported as such, never turned into a truthy payload."""
    coordinator = _asu_coordinator(hass)
    mock_resp = MagicMock()
    mock_resp.status = 404
    mock_resp.json = AsyncMock(return_value={"detail": "Not Found"})
    mock_session = MagicMock(spec=aiohttp.ClientSession)
    mock_session.get.return_value.__aenter__.return_value = mock_resp

    assert await coordinator._fetch_asu_json_status(mock_session, "u") == (404, None)
    assert await coordinator._fetch_asu_json(mock_session, "u") is None


@pytest.mark.asyncio
async def test_asu_overview_404_is_not_asu_support(hass: HomeAssistant) -> None:
    """A server answering 404 (e.g. the old /api/v1/info) must not mean 'supported'."""
    coordinator = _asu_coordinator(hass)
    data = _release_router_data()
    fetch, _ = _fake_fetch({})

    with patch.object(coordinator, "_fetch_asu_json_status", side_effect=fetch):
        await coordinator._check_asu_update(data)

    assert data.asu_status == "error"
    assert data.asu_supported is False
    assert data.asu_update_available is False
