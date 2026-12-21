"""Tests for firmware update backup failure and URL resolution."""

from unittest.mock import ANY, AsyncMock, MagicMock, patch

import aiohttp
import pytest
from homeassistant.core import HomeAssistant

from custom_components.openwrt.api import firmware_install
from custom_components.openwrt.api.firmware_install import (
    FIRMWARE_FLASHING,
    FIRMWARE_JOB_CANCELLED,
    FIRMWARE_JOB_EXIT,
    FIRMWARE_JOB_RUNNING,
    FIRMWARE_JOB_STARTED,
    FIRMWARE_JOB_TOO_LATE,
)
from custom_components.openwrt.coordinator import OpenWrtData, OpenWrtDataCoordinator
from custom_components.openwrt.update import OpenWrtUpdateEntity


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
async def test_sysupgrade_command_has_no_trailing_rm() -> None:
    """Test that install_firmware does not append a trailing 'rm -f /tmp/firmware.bin'."""
    from custom_components.openwrt.api.luci_rpc import LuciRpcClient
    from custom_components.openwrt.api.ssh import SshClient
    from custom_components.openwrt.api.ubus import UbusClient

    ubus_client = UbusClient(
        MagicMock(), MagicMock(), host="192.168.1.1", username="root", password="pwd"
    )
    luci_client = LuciRpcClient(
        MagicMock(), MagicMock(), host="192.168.1.1", username="root", password="pwd"
    )
    ssh_client = SshClient(
        MagicMock(), MagicMock(), host="192.168.1.1", username="root", password="pwd"
    )

    for client in (ubus_client, luci_client, ssh_client):
        router = _FakeJobRouter([f"{FIRMWARE_FLASHING}\n{FIRMWARE_JOB_EXIT}0"])
        with (
            patch.object(client, "_firmware_exec", router),
            patch.object(firmware_install, "FIRMWARE_POLL_INTERVAL", 0),
        ):
            await client.install_firmware(
                "http://example.com/firmware.bin", keep_settings=True, force=False
            )
        (cmd,) = router.launches
        assert "sysupgrade" in cmd
        assert "rm -f /tmp/firmware.bin )" not in cmd


@pytest.mark.asyncio
async def test_firmware_update_disabled(hass: HomeAssistant) -> None:
    """Test that check_firmware_update is not called and entity is not created when disabled."""
    from custom_components.openwrt.const import CONF_CHECK_FIRMWARE_UPDATES, DOMAIN
    from custom_components.openwrt.update import async_setup_entry

    entry = MagicMock()
    entry.entry_id = "test_entry_id_fw_disabled"
    entry.options = {CONF_CHECK_FIRMWARE_UPDATES: False, "update_interval": 30}
    entry.data = {"host": "192.168.1.1"}

    # We will test update.py entity creation
    coordinator = MagicMock(spec=OpenWrtDataCoordinator)
    coordinator.data = OpenWrtData()
    coordinator.data.permissions = MagicMock()
    coordinator.async_add_listener = MagicMock()
    coordinator.router_id = "test_router"
    coordinator.data.permissions.read_system = True

    hass.data[DOMAIN] = {entry.entry_id: {"coordinator": coordinator}}

    async_add_entities = MagicMock()

    await async_setup_entry(hass, entry, async_add_entities)

    added_entities = (
        async_add_entities.call_args[0][0] if async_add_entities.call_args else []
    )
    assert not any(isinstance(e, OpenWrtUpdateEntity) for e in added_entities)

    # Now verify it's added if True
    entry.options = {CONF_CHECK_FIRMWARE_UPDATES: True, "update_interval": 30}

    await async_setup_entry(hass, entry, async_add_entities)

    added_entities = (
        async_add_entities.call_args[0][0] if async_add_entities.call_args else []
    )
    assert any(isinstance(e, OpenWrtUpdateEntity) for e in added_entities)


# --- Verified firmware download ---

SHA = "ab" * 32


def test_sysupgrade_command_verifies_checksum_and_tls() -> None:
    """The command checks TLS and the checksum, and never forces sysupgrade."""
    from custom_components.openwrt.api.firmware_install import (
        FIRMWARE_CHECKSUM_MISMATCH,
        build_sysupgrade_command,
    )

    cmd = build_sysupgrade_command(
        "https://example.com/fw.bin", keep_settings=True, sha256=SHA.upper()
    )
    assert "--no-check-certificate" not in cmd
    assert "curl -k" not in cmd
    assert "sysupgrade -F" not in cmd
    assert cmd.index("curl -fL") < cmd.index("uclient-fetch") < cmd.index("wget")
    assert f'= "{SHA}" ]' in cmd
    assert cmd.index("sha256sum") < cmd.index("sysupgrade /tmp/firmware.bin")
    assert FIRMWARE_CHECKSUM_MISMATCH in cmd
    assert cmd.endswith("sysupgrade /tmp/firmware.bin")

    no_sum = build_sysupgrade_command("https://example.com/fw.bin")
    assert "sha256sum" not in no_sum
    assert build_sysupgrade_command("u", keep_settings=False).endswith(
        "sysupgrade -n /tmp/firmware.bin"
    )


def test_sysupgrade_command_rejects_malformed_checksum() -> None:
    """A checksum that is not 64 hex digits never reaches the shell."""
    from custom_components.openwrt.api.firmware_install import (
        FirmwareInstallError,
        build_sysupgrade_command,
    )

    with pytest.raises(FirmwareInstallError):
        build_sysupgrade_command("u", sha256='"; reboot; echo "')


@pytest.mark.asyncio
async def test_install_firmware_raises_on_checksum_mismatch() -> None:
    """Each client turns the router's mismatch marker into an error."""
    from custom_components.openwrt.api.firmware_install import (
        FIRMWARE_CHECKSUM_MISMATCH,
        FirmwareInstallError,
    )
    from custom_components.openwrt.api.luci_rpc import LuciRpcClient
    from custom_components.openwrt.api.ssh import SshClient
    from custom_components.openwrt.api.ubus import UbusClient

    kwargs = {"host": "192.0.2.1", "username": "root", "password": "pwd"}
    for client in (
        UbusClient(MagicMock(), MagicMock(), **kwargs),
        LuciRpcClient(MagicMock(), MagicMock(), **kwargs),
        SshClient(MagicMock(), MagicMock(), **kwargs),
    ):
        router = _FakeJobRouter([f"{FIRMWARE_CHECKSUM_MISMATCH}\n{FIRMWARE_JOB_EXIT}1"])
        with (
            patch.object(client, "_firmware_exec", router),
            patch.object(firmware_install, "FIRMWARE_POLL_INTERVAL", 0),
            pytest.raises(FirmwareInstallError, match="checksum mismatch"),
        ):
            await client.install_firmware("https://example.com/fw.bin", sha256=SHA)
        assert "sha256sum" in router.launches[0]


@pytest.mark.asyncio
async def test_custom_build_install_passes_checksum_without_force(
    hass: HomeAssistant,
) -> None:
    """Custom repository images are verified and not flashed with -F."""
    entry = MagicMock()
    entry.entry_id = "test_entry_id"
    entry.options = {"auto_backup": False}
    entry.data = {"host": "192.0.2.1"}

    coordinator = MagicMock(spec=OpenWrtDataCoordinator)
    coordinator.hass = hass
    coordinator.config_entry = entry
    coordinator.client = AsyncMock()
    coordinator.router_id = "00:00:5e:00:53:01"
    coordinator.data = OpenWrtData()
    coordinator.data.is_custom_build = True
    coordinator.data.firmware_install_url = "https://example.com/fw-sysupgrade.bin"
    coordinator.data.firmware_checksum = SHA

    entity = OpenWrtUpdateEntity(coordinator, entry)
    entity.hass = hass
    await entity.async_install(version=None, backup=False)
    coordinator.async_set_rebooting.assert_called_once_with(ANY)

    coordinator.client.install_firmware.assert_awaited_once_with(
        "https://example.com/fw-sysupgrade.bin",
        keep_settings=True,
        force=False,
        sha256=SHA,
    )
