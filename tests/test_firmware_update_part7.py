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


@pytest.mark.asyncio
async def test_asu_profile_404_is_unsupported(hass: HomeAssistant) -> None:
    """Target listed, but the board's profile JSON is 404: ASU does not support it."""
    coordinator = _asu_coordinator(hass)
    data = _release_router_data()
    fetch, calls = _fake_fetch({f"{ASU}/json/v1/overview.json": (200, _overview())})

    with patch.object(coordinator, "_fetch_asu_json_status", side_effect=fetch):
        await coordinator._check_asu_update(data)

    assert data.asu_status == "unsupported"
    assert data.asu_supported is False
    assert data.asu_update_available is False
    assert (
        f"{ASU}/json/v1/releases/24.10.8/targets/ath79/generic/tplink_archer-c7-v2.json"
        in calls
    )
    assert not any("/api/v1/info" in url for url in calls)


@pytest.mark.asyncio
async def test_asu_available_sets_update(hass: HomeAssistant) -> None:
    """Overview lists the target and the profile JSON exists: ASU is available."""
    coordinator = _asu_coordinator(hass)
    coordinator.client.get_installed_packages = AsyncMock(return_value=["tailscale"])
    data = _release_router_data()
    profile_url = (
        f"{ASU}/json/v1/releases/24.10.8/targets/ath79/generic/tplink_archer-c7-v2.json"
    )
    fetch, _ = _fake_fetch(
        {
            f"{ASU}/json/v1/overview.json": (200, _overview()),
            profile_url: (200, {"version_number": "24.10.8", "version_code": "r1"}),
        }
    )

    with patch.object(coordinator, "_fetch_asu_json_status", side_effect=fetch):
        await coordinator._check_asu_update(data)

    assert data.asu_status == "available"
    assert data.asu_supported is True
    assert data.asu_update_available is True
    assert data.asu_target_version == "24.10.8"
    assert data.asu_profile == "tplink_archer-c7-v2"


@pytest.mark.asyncio
async def test_asu_branch_with_zero_targets_is_temporarily_unavailable(
    hass: HomeAssistant,
) -> None:
    """Right after a release the branch is listed with no targets: wait, don't fall back."""
    coordinator = _asu_coordinator(hass)
    data = _release_router_data()
    data.firmware_latest_version = "25.12.6"
    fetch, calls = _fake_fetch({f"{ASU}/json/v1/overview.json": (200, _overview())})

    with patch.object(coordinator, "_fetch_asu_json_status", side_effect=fetch):
        await coordinator._check_asu_update(data)

    assert data.asu_status == "temporarily_unavailable"
    assert data.asu_supported is True
    assert data.asu_update_available is False
    assert "25.12" in data.asu_status_reason
    assert calls == [f"{ASU}/json/v1/overview.json"]


@pytest.mark.asyncio
async def test_asu_unlisted_newer_version_is_temporarily_unavailable(
    hass: HomeAssistant,
) -> None:
    """A release newer than anything ASU lists is 'not yet', not 'unsupported'."""
    coordinator = _asu_coordinator(hass)
    data = _release_router_data()
    data.firmware_latest_version = "25.12.7"
    fetch, _ = _fake_fetch({f"{ASU}/json/v1/overview.json": (200, _overview())})

    with patch.object(coordinator, "_fetch_asu_json_status", side_effect=fetch):
        await coordinator._check_asu_update(data)

    assert data.asu_status == "temporarily_unavailable"


@pytest.mark.asyncio
async def test_install_refused_while_asu_temporarily_unavailable(
    hass: HomeAssistant,
) -> None:
    """The stock image is never flashed as a fallback when ASU is only 'not yet'."""
    data = _stock_url_data()
    data.asu_status = "temporarily_unavailable"
    data.asu_status_reason = "The ASU server has not indexed any targets for 25.12 yet"
    data.asu_supported = True
    entity, coordinator = _entity(hass, data)

    can_install, reason = entity._check_installability(data)
    assert can_install is False
    assert "temporarily unavailable" in reason
    with pytest.raises(HomeAssistantError, match="temporarily unavailable"):
        await entity.async_install(version=None, backup=False)
    coordinator.client.install_firmware.assert_not_called()
    coordinator.client.create_backup.assert_not_called()


@pytest.mark.asyncio
async def test_install_refused_when_asu_supported_without_newer_build(
    hass: HomeAssistant,
) -> None:
    """ASU supports the board but has no newer build: refuse, don't flash stock."""
    data = _stock_url_data()
    data.asu_status = "available"
    data.asu_supported = True
    data.asu_update_available = False
    entity, coordinator = _entity(hass, data)

    with pytest.raises(HomeAssistantError, match="would remove every package"):
        await entity.async_install(version=None, backup=False)
    coordinator.client.install_firmware.assert_not_called()


@pytest.mark.asyncio
async def test_stock_install_refused_when_router_has_extra_packages(
    hass: HomeAssistant,
) -> None:
    """ASU unsupported: the stock image is refused if it would drop packages."""
    data = _stock_url_data()
    data.asu_status = "unsupported"
    entity, coordinator = _entity(hass, data)
    coordinator.async_get_non_default_packages = AsyncMock(
        return_value=["mwan3", "pbr", "tailscale"]
    )

    with pytest.raises(HomeAssistantError, match="mwan3, pbr, tailscale"):
        await entity.async_install(version=None, backup=False)
    coordinator.client.install_firmware.assert_not_called()


@pytest.mark.asyncio
async def test_stock_install_refused_when_packages_unknown(
    hass: HomeAssistant,
) -> None:
    """If the package comparison cannot be made, the stock image is refused."""
    data = _stock_url_data()
    data.asu_status = "error"
    entity, coordinator = _entity(hass, data)
    coordinator.async_get_non_default_packages = AsyncMock(return_value=None)

    with pytest.raises(HomeAssistantError, match="could not confirm"):
        await entity.async_install(version=None, backup=False)
    coordinator.client.install_firmware.assert_not_called()


@pytest.mark.asyncio
async def test_stock_install_allowed_for_stock_router_without_asu(
    hass: HomeAssistant,
) -> None:
    """ASU unsupported and nothing beyond the stock image: flashing stock is fine."""
    data = _stock_url_data()
    data.asu_status = "unsupported"
    entity, coordinator = _entity(hass, data)

    await entity.async_install(version=None, backup=False)
    coordinator.client.install_firmware.assert_awaited_once()
    call = coordinator.client.install_firmware.call_args
    assert call.args[0] == data.firmware_install_url
    assert call.kwargs["keep_settings"] is True
    assert call.kwargs["force"] is False
