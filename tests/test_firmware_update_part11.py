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


# --- apk world entries that are not package names ---

WORLD_WITH_CONSTRAINTS = (
    "__OPENWRT_HA_PKG_LIST__\n"
    "base-files\n"
    "!wpad-basic-mbedtls\n"
    "wpad-mbedtls\n"
    "kernel=6.12.112~f0a7348f9cb959e1bf4d0447669b031e-r1\n"
    "tailscale>=1.80\n"
    "pbr@custom\n"
    "libnghttp2-14\n"
    "__OPENWRT_HA_PKG_READ_OK__\n"
)
CLEAN_WORLD = [
    "base-files",
    "wpad-mbedtls",
    "kernel",
    "tailscale",
    "pbr",
    "libnghttp2-14",
]


@pytest.mark.asyncio
async def test_world_exclusions_and_constraints_are_not_package_names() -> None:
    """'!pkg' entries are dropped and constraint suffixes are stripped."""
    from custom_components.openwrt.api.ssh import SshClient

    client = SshClient(
        MagicMock(), MagicMock(), host="192.0.2.1", username="root", password="pwd"
    )
    with patch.object(
        client,
        "execute_command",
        new_callable=AsyncMock,
        return_value=WORLD_WITH_CONSTRAINTS,
    ):
        assert await client.get_user_installed_packages() == CLEAN_WORLD


@pytest.mark.asyncio
async def test_asu_payload_gets_only_clean_world_names(hass: HomeAssistant) -> None:
    """End to end: a world with '!pkg' and constraints yields a valid payload."""
    from custom_components.openwrt.api.ssh import SshClient
    from custom_components.openwrt.helpers.asu import AsuClient

    data = _release_router_data()
    data.asu_status = "available"
    data.asu_supported = True
    data.asu_update_available = True
    data.asu_target_version = "25.12.6"
    entity, coordinator = _entity(hass, data)
    coordinator._get_target = MagicMock(side_effect=lambda t: t)
    ssh = SshClient(
        MagicMock(), MagicMock(), host="192.0.2.1", username="root", password="pwd"
    )
    coordinator.client = ssh

    payloads: list[dict] = []

    async def fake_request(method, path, payload=None, timeout=60.0):
        payloads.append(payload)
        raise RuntimeError("stop after the build request")

    with (
        patch.object(
            ssh,
            "execute_command",
            new_callable=AsyncMock,
            return_value=WORLD_WITH_CONSTRAINTS,
        ),
        patch.object(AsuClient, "_request", side_effect=fake_request),
        pytest.raises(HomeAssistantError),
    ):
        await entity.async_install(version=None, backup=False)

    assert payloads[0]["packages"] == CLEAN_WORLD
    assert not any(p.startswith("!") for p in payloads[0]["packages"])


@pytest.mark.asyncio
async def test_asu_refuses_invalid_package_names_before_requesting(
    hass: HomeAssistant,
) -> None:
    """A name ASU would reject is named in the error and nothing is sent."""
    from custom_components.openwrt.helpers.asu import AsuClient

    data = _release_router_data()
    data.asu_status = "available"
    data.asu_supported = True
    data.asu_update_available = True
    entity, coordinator = _entity(hass, data)
    coordinator.client.get_user_installed_packages = AsyncMock(
        return_value=["base-files", "odd$name"]
    )

    with (
        patch.object(AsuClient, "_request", new_callable=AsyncMock) as mock_request,
        pytest.raises(HomeAssistantError, match=r"odd\$name"),
    ):
        await entity.async_install(version=None, backup=False)
    mock_request.assert_not_called()
    coordinator.client.install_firmware.assert_not_called()


@pytest.mark.asyncio
async def test_revision_change_after_upgrade_clears_stale_offer() -> None:
    """After a flash, installed_version follows and the old offer disappears."""
    from custom_components.openwrt.api.base import DeviceInfo
    from custom_components.openwrt.coordinator import FIRMWARE_CHECK_INTERVAL

    coordinator, entry, data = _upgrade_coordinator()
    entity = OpenWrtUpdateEntity(coordinator, entry)

    # Before the upgrade: the last check found 25.12.6
    coordinator._firmware_checked = True
    coordinator._async_sync_firmware_state(data)
    data.firmware_latest_version = "25.12.6"
    data.firmware_upgradable = True
    data.firmware_install_url = "https://downloads.example.com/fw-sysupgrade.bin"
    coordinator._last_uptime = data.system_resources.uptime
    assert entity.installed_version == "25.12.5 (r33051-f5dae5ece4)"
    assert entity.latest_version == "25.12.6"

    # The router comes back on the new firmware (uptime went backwards).
    # get_all_data reuses the same data object with its cached device info.
    data.system_resources.uptime = 60
    new_info = DeviceInfo(
        release_version="25.12.6",
        release_revision="r33311-981c978eff",
        firmware_version="25.12.6 (r33311-981c978eff)",
        target="qualcommax/ipq807x",
        board_name="vendor,board",
    )
    coordinator.client.async_refresh_device_info = AsyncMock(return_value=new_info)

    await coordinator._async_refresh_device_info_after_reboot(data)
    coordinator._async_sync_firmware_state(data)

    coordinator.client.async_refresh_device_info.assert_awaited_once()
    assert entity.installed_version == "25.12.6 (r33311-981c978eff)"
    # No stale offer: latest equals installed until the re-check runs
    assert entity.latest_version == entity.installed_version
    assert data.firmware_upgradable is False
    assert data.firmware_install_url == ""
    assert data.firmware_latest_version == ""

    # The re-check is due about two minutes later, not after six hours
    interval = FIRMWARE_CHECK_INTERVAL.total_seconds()
    assert 1000.0 + 60 - coordinator._last_firmware_check <= interval
    assert 1000.0 + 121 - coordinator._last_firmware_check > interval


@pytest.mark.asyncio
async def test_device_info_not_refreshed_without_reboot() -> None:
    """Ordinary polls keep the cached device info (no extra router calls)."""
    coordinator, _entry, data = _upgrade_coordinator()
    coordinator._last_uptime = 50000
    data.system_resources.uptime = 50030
    coordinator.client.async_refresh_device_info = AsyncMock()

    await coordinator._async_refresh_device_info_after_reboot(data)
    coordinator.client.async_refresh_device_info.assert_not_called()

    # Same revision on the next sync: the found update is kept
    coordinator._async_sync_firmware_state(data)
    data.firmware_latest_version = "25.12.6"
    data.firmware_upgradable = True
    coordinator._async_sync_firmware_state(data)
    assert data.firmware_upgradable is True
    assert data.firmware_latest_version == "25.12.6"
