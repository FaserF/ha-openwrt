"""Pytest configuration and fixtures for the OpenWrt integration tests."""

import asyncio
import importlib.machinery
import sys
import types
from collections.abc import Generator
from dataclasses import dataclass
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

# Ensure Unix-specific modules are shimmed on Windows so pytest and HA test helpers work seamlessly
if sys.platform == "win32":
    if "fcntl" not in sys.modules:
        fcntl_mock = types.ModuleType("fcntl")
        fcntl_mock.LOCK_EX = 2
        fcntl_mock.LOCK_NB = 4
        fcntl_mock.LOCK_SH = 1
        fcntl_mock.LOCK_UN = 8
        fcntl_mock.flock = MagicMock()
        sys.modules["fcntl"] = fcntl_mock

    if "resource" not in sys.modules:
        resource_mock = types.ModuleType("resource")
        resource_mock.RLIMIT_NOFILE = 7
        resource_mock.getrlimit = MagicMock(return_value=(1024, 2048))
        resource_mock.setrlimit = MagicMock()
        sys.modules["resource"] = resource_mock

import pytest


# Attempt to mock Home Assistant if it is not installed
# Mock Home Assistant modules always to avoid collection errors
def mock_submodule(name):
    """Recursively mock submodules to ensure they are available in sys.modules."""
    parts = name.split(".")
    for i in range(1, len(parts) + 1):
        full_name = ".".join(parts[:i])
        if full_name not in sys.modules:
            mock = MagicMock()
            mock.__spec__ = importlib.machinery.ModuleSpec(
                full_name, None, is_package=True
            )
            mock.__path__ = []
            sys.modules[full_name] = mock
            if i > 1:
                parent_name = ".".join(parts[: i - 1])
                setattr(sys.modules[parent_name], parts[i - 1], mock)


@dataclass(frozen=True, kw_only=True)
class MockEntityDescription:
    """Base class for mocked entity descriptions."""

    key: str
    name: str | None = None
    icon: str | None = None
    entity_category: Any | None = None
    entity_registry_enabled_default: bool = True
    translation_key: str | None = None
    translation_placeholders: dict[str, str] | None = None
    native_unit_of_measurement: str | None = None
    device_class: Any | None = None
    state_class: Any | None = None
    options: list[str] | None = None
    suggested_display_precision: int | None = None
    is_on_fn: Any | None = None
    available_fn: Any | None = None


class MockEntity:
    """Base class for mocked entities."""

    _attr_has_entity_name: bool = False
    _attr_unique_id: str | None = None
    _attr_name: str | None = None
    _attr_device_info: Any | None = None
    _attr_extra_state_attributes: dict[str, Any] | None = None
    _attr_entity_registry_enabled_default: bool = True

    @property
    def entity_registry_enabled_default(self) -> bool:
        return self._attr_entity_registry_enabled_default

    @property
    def unique_id(self) -> str | None:
        return self._attr_unique_id

    @property
    def name(self) -> str | None:
        return self._attr_name

    def __init__(self, *args, **kwargs):
        pass

    def async_write_ha_state(self):
        pass

    async def async_update_ha_state(self, force_refresh=False):
        pass


class MockCoordinatorEntity(MockEntity):
    """Base class for mocked coordinator entities."""

    def __init__(self, coordinator, *args, **kwargs):
        self.coordinator = coordinator
        super().__init__(*args, **kwargs)

    @classmethod
    def __class_getitem__(cls, _):
        return cls


# Helper to ensure we return classes when accessed from MagicMock
def create_mock_class(base_class):
    mock = MagicMock()
    mock.__iter__ = None  # Prevent being treated as iterable
    return mock


# Pre-populate sys.modules with proper classes BEFORE any imports
platforms = [
    "sensor",
    "binary_sensor",
    "switch",
    "button",
    "light",
    "update",
    "device_tracker",
    "event",
    "number",
    "image",
]
for platform in platforms:
    module_name = f"homeassistant.components.{platform}"
    mock_module = MagicMock()

    # Generic Entity and Description classes for the platform
    ent_class_name = "".join([n.capitalize() for n in platform.split("_")]) + "Entity"
    desc_class_name = (
        "".join([n.capitalize() for n in platform.split("_")]) + "EntityDescription"
    )
    setattr(mock_module, ent_class_name, MockEntity)
    setattr(mock_module, desc_class_name, MockEntityDescription)

    # Specific common entity classes
    if platform == "device_tracker":
        mock_module.ScannerEntity = MockEntity
        mock_module.TrackerEntity = MockEntity
        mock_module.SourceType = MagicMock()

    sys.modules[module_name] = mock_module

mock_submodule("homeassistant.util.hass_dict")
mock_submodule("homeassistant.util.network")
mock_submodule("homeassistant.helpers.service")
mock_submodule("homeassistant.helpers.redact")
mock_submodule("homeassistant.auth")
mock_submodule("homeassistant.auth.providers")
mock_submodule("homeassistant.auth.providers.homeassistant")
mock_submodule("homeassistant.components.http")
mock_submodule("homeassistant.components.frontend")


def _make_ha_mock(name: str) -> MagicMock:
    m = MagicMock()
    m.__spec__ = importlib.machinery.ModuleSpec(name, None, is_package=True)
    m.__path__ = []
    return m


# Other required classes
sys.modules["homeassistant.exceptions"] = _make_ha_mock("homeassistant.exceptions")
sys.modules["homeassistant.const"] = _make_ha_mock("homeassistant.const")
core_mock = _make_ha_mock("homeassistant.core")
core_mock.callback = lambda x: x
sys.modules["homeassistant.core"] = core_mock
sys.modules["homeassistant.helpers"] = _make_ha_mock("homeassistant.helpers")
sys.modules["homeassistant.helpers.entity"] = _make_ha_mock(
    "homeassistant.helpers.entity"
)
sys.modules["homeassistant.helpers.entity"].EntityDescription = MockEntityDescription
sys.modules["homeassistant.helpers.entity"].Entity = MockEntity


class MockDataUpdateCoordinator:
    def __init__(self, *args, **kwargs):
        self.data = None
        self.name = kwargs.get("name", "Unknown")
        self.config_entry = kwargs.get("config_entry")
        self.hass = args[0] if args else kwargs.get("hass")

    async def async_config_entry_first_refresh(self):
        pass

    def __class_getitem__(cls, _):
        return cls


sys.modules["homeassistant.helpers.update_coordinator"] = _make_ha_mock(
    "homeassistant.helpers.update_coordinator"
)
sys.modules[
    "homeassistant.helpers.update_coordinator"
].CoordinatorEntity = MockCoordinatorEntity
sys.modules[
    "homeassistant.helpers.update_coordinator"
].DataUpdateCoordinator = MockDataUpdateCoordinator


class MockConfigFlow:
    """Mock ConfigFlow."""

    VERSION = 1
    # Like Home Assistant's FlowHandler, for flows whose __init__ skips this one
    context = types.MappingProxyType({})

    def __init__(self, *args, **kwargs):
        self.hass = None
        self.context = {}
        self.unique_id: str | None = None

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__()

    @property
    def source(self) -> str | None:
        return self.context.get("source")

    async def async_set_unique_id(self, unique_id, *, raise_on_progress=True):
        self.unique_id = unique_id

    def _abort_if_unique_id_configured(self, *args, **kwargs):
        pass

    def _async_abort_entries_match(self, match_dict=None):
        pass

    def async_show_form(self, *args, **kwargs):
        return {
            "type": "FORM",
            "step_id": kwargs.get("step_id"),
            "data_schema": kwargs.get("data_schema"),
            "errors": kwargs.get("errors"),
            "description_placeholders": kwargs.get("description_placeholders"),
        }

    def async_create_entry(self, *args, **kwargs):
        return {
            "type": "CREATE_ENTRY",
            "title": kwargs.get("title"),
            "data": kwargs.get("data"),
        }

    def async_abort(self, *args, **kwargs):
        return {"type": "ABORT", "reason": kwargs.get("reason")}

    def async_show_menu(self, *args, **kwargs):
        return {"type": "MENU", **kwargs}

    def async_show_progress(self, *args, **kwargs):
        return {"type": "SHOW_PROGRESS", **kwargs}

    def async_show_progress_done(self, *, next_step_id):
        return {"type": "SHOW_PROGRESS_DONE", "step_id": next_step_id}

    def async_update_reload_and_abort(
        self, entry, *, data=None, data_updates=None, options=None, **kwargs
    ):
        # As in Home Assistant: update the entry, schedule a reload, abort
        if data is None:
            data = {**entry.data, **(data_updates or {})}
        changes = {"data": data}
        if options is not None:
            changes["options"] = options
        self.hass.config_entries.async_update_entry(entry=entry, **changes)
        self.hass.config_entries.async_schedule_reload(entry.entry_id)
        return self.async_abort(reason=f"{self.source}_successful")


class MockOptionsFlow(MockConfigFlow):
    """Mock OptionsFlow."""


sys.modules["homeassistant.config_entries"] = MagicMock()
sys.modules["homeassistant.config_entries"].ConfigFlow = MockConfigFlow
sys.modules["homeassistant.config_entries"].OptionsFlow = MockOptionsFlow
sys.modules["homeassistant.config_entries"].OptionsFlowWithReload = MockOptionsFlow
sys.modules["homeassistant.config_entries"].ConfigEntry = MagicMock()
sys.modules["homeassistant.config_entries"].SOURCE_RECONFIGURE = "reconfigure"
sys.modules["homeassistant.config_entries"].SOURCE_REAUTH = "reauth"
# "from homeassistant import config_entries" reads the attribute on the parent
# package, so it has to point at the same stub as sys.modules.
sys.modules["homeassistant"].config_entries = sys.modules[
    "homeassistant.config_entries"
]

const_mock = sys.modules["homeassistant.const"]
const_mock.CONF_HOST = "host"
const_mock.CONF_USERNAME = "username"
const_mock.CONF_PASSWORD = "password"
const_mock.CONF_PORT = "port"

ha_mocks = [
    "homeassistant.core",
    "homeassistant.config_entries",
    "homeassistant.helpers",
    "homeassistant.helpers.aiohttp_client",
    "homeassistant.helpers.config_validation",
    "homeassistant.helpers.device_registry",
    "homeassistant.helpers.entity_platform",
    "homeassistant.helpers.issue_registry",
    "homeassistant.helpers.service_info",
    "homeassistant.helpers.service_info.ssdp",
    "homeassistant.helpers.service_info.dhcp",
    "homeassistant.helpers.service_info.zeroconf",
    "homeassistant.helpers.typing",
    "homeassistant.components.diagnostics",
    "homeassistant.components.repairs",
    "homeassistant.util",
]

for mock_name in ha_mocks:
    mock_submodule(mock_name)

# Fix device_registry mocks to behave logically
dr_mock = MagicMock()


def _mock_format_mac(mac: str) -> str:
    if not mac:
        return mac
    clean = mac.replace(":", "").replace("-", "").lower()
    if len(clean) == 12:
        return ":".join(clean[i : i + 2] for i in range(0, 12, 2))
    return mac.lower()


dr_mock.DeviceInfo = dict
dr_mock.ChildDeviceInfo = dict
dr_mock.format_mac.side_effect = _mock_format_mac
sys.modules["homeassistant.helpers.device_registry"] = dr_mock
if "homeassistant.helpers" in sys.modules:
    sys.modules["homeassistant.helpers"].device_registry = dr_mock


# Define specific exceptions
class MockException(Exception):
    """Stands in for HomeAssistantError, which also takes translation arguments."""

    def __init__(
        self,
        *args,
        translation_domain=None,
        translation_key=None,
        translation_placeholders=None,
    ):
        super().__init__(*args)
        self.translation_domain = translation_domain
        self.translation_key = translation_key
        self.translation_placeholders = translation_placeholders


class UpdateFailed(MockException):
    pass


# Separate from UpdateFailed, as in Home Assistant: the coordinator lets it through
class ConfigEntryAuthFailed(MockException):
    pass


sys.modules["homeassistant.exceptions"].ConfigEntryAuthFailed = ConfigEntryAuthFailed
sys.modules["homeassistant.exceptions"].ConfigEntryNotReady = MockException
sys.modules["homeassistant.exceptions"].HomeAssistantError = MockException
sys.modules["homeassistant.exceptions"].ServiceValidationError = type(
    "ServiceValidationError", (MockException,), {}
)
sys.modules["homeassistant.helpers.update_coordinator"].UpdateFailed = UpdateFailed


# Constants and Enums
class MockEnum(str):
    def __getattr__(self, name):
        return name


sys.modules["homeassistant.const"].UnitOfTime = MockEnum("UnitOfTime")
sys.modules["homeassistant.const"].PERCENTAGE = "%"
sys.modules["homeassistant.components.sensor"].SensorStateClass = MockEnum(
    "SensorStateClass",
)
sys.modules["homeassistant.components.sensor"].SensorDeviceClass = MockEnum(
    "SensorDeviceClass",
)
sys.modules[
    "homeassistant.components.binary_sensor"
].BinarySensorDeviceClass = MockEnum("BinarySensorDeviceClass")
sys.modules["homeassistant.components.update"].UpdateDeviceClass = MockEnum(
    "UpdateDeviceClass",
)
sys.modules["homeassistant.components.update"].UpdateEntityFeature = (
    types.SimpleNamespace(
        INSTALL=1, BACKUP=2, PROGRESS=4, SPECIFIC_VERSION=8, RELEASE_NOTES=16
    )
)


@pytest.fixture(autouse=True)
def no_ssh_socket() -> Generator[MagicMock]:
    """Tests mock paramiko, so the SSH client gets no real TCP connection."""
    with patch("socket.create_connection") as create_connection:
        yield create_connection


@pytest.fixture(autouse=True)
def no_privacy_step(monkeypatch: pytest.MonkeyPatch) -> None:
    """Create new entries at once; tests/test_privacy_step.py covers the notice."""
    from custom_components.openwrt.config_flow_base import BaseConfigFlow

    monkeypatch.setattr(BaseConfigFlow, "PRIVACY_STEP_ENABLED", False)


@pytest.fixture
def mock_setup_entry() -> Generator[AsyncMock]:
    """Override async_setup_entry."""
    with patch(
        "custom_components.openwrt.async_setup_entry",
        return_value=True,
    ) as mock_setup_entry:
        yield mock_setup_entry


@pytest.fixture
def mock_ubus_client() -> Generator[AsyncMock]:
    """Mock the Ubus API client."""
    with patch(
        "custom_components.openwrt.api.ubus.UbusClient",
        autospec=True,
    ) as mock_client:
        client = mock_client.return_value
        client.connect = AsyncMock()
        client.get_all_data = AsyncMock()
        client.get_all_data.return_value = AsyncMock()
        client.connected = True
        yield client


@pytest.fixture
def hass() -> MagicMock:
    """Mock HomeAssistant object."""
    mock_hass = MagicMock()
    mock_hass.config_entries = MagicMock()
    mock_hass.config_entries.flow = AsyncMock()
    mock_hass.data = {}
    mock_hass.services = MagicMock()
    mock_hass.services.has_service = MagicMock(return_value=False)
    mock_hass.services.async_register = MagicMock()
    return mock_hass


async def _run_step(flow: Any, step: Any) -> Any:
    """Await a flow step and, like Home Assistant, follow it through progress."""

    def create_task(coro: Any, *args: Any, **kwargs: Any) -> asyncio.Task:
        return asyncio.get_running_loop().create_task(coro)

    with patch.object(flow.hass, "async_create_task", side_effect=create_task):
        result = await step
        while isinstance(result, dict) and result["type"] in (
            "SHOW_PROGRESS",
            "SHOW_PROGRESS_DONE",
        ):
            if result["type"] == "SHOW_PROGRESS":
                await asyncio.wait({result["progress_task"]})
            result = await getattr(flow, f"async_step_{result['step_id']}")()
    return result


@pytest.fixture
def run_step() -> Any:
    """Return a helper that awaits a flow step through any progress it shows."""
    return _run_step


if sys.platform == "win32":
    try:
        import socket as _socket

        import pytest_socket as _pytest_socket

        _orig_disable_socket = _pytest_socket.disable_socket

        def _windows_disable_socket(allow_unix_socket: bool = False) -> None:
            """Wrap disable_socket to allow loopback sockets needed by asyncio ProactorEventLoop on Windows."""
            _true = _pytest_socket._true_socket

            class WindowsGuardedSocket(_true):  # type: ignore[valid-type]
                """Allow loopback TCP socketpairs (needed by asyncio on Windows)."""

                def __new__(cls, family=-1, type=-1, proto=-1, fileno=None):  # noqa: A002
                    # Allow AF_INET loopback sockets (needed for ProactorEventLoop.socketpair)
                    if family == _socket.AF_INET or family == _socket.AF_INET6:
                        return _true.__new__(cls, family, type, proto, fileno)
                    raise _pytest_socket.SocketBlockedError()

            _socket.socket = WindowsGuardedSocket

        _pytest_socket.disable_socket = _windows_disable_socket
    except (ImportError, AttributeError):
        pass
