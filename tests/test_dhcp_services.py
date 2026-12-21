"""Tests for the OpenWrt static DHCP lease actions."""

import asyncio
import copy
import sys
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
import voluptuous as vol
from homeassistant.core import SupportsResponse

from custom_components.openwrt import services_dhcp
from custom_components.openwrt.api.base import OpenWrtCommandError
from custom_components.openwrt.api.models import DhcpLease
from custom_components.openwrt.const import DATA_CLIENT, DOMAIN
from custom_components.openwrt.services import register_services

# conftest mocks homeassistant.config_entries and .exceptions, but the real
# async_get_config_entry still checks against the real classes of its own module
HA_SERVICE = sys.modules["homeassistant.helpers.service"]

ENTRY = "entry1"
NAS = "00:11:22:33:44:01"
TV = "00:11:22:33:44:02"
LAPTOP_WIFI = "00:11:22:33:44:03"
LAPTOP_ETH = "00:11:22:33:44:04"
NEW = "00:11:22:33:44:05"

SECTIONS: dict[str, dict[str, Any]] = {
    "cfgdns": {".type": "dnsmasq", ".index": 0},
    "lan": {".type": "dhcp", ".index": 1, "interface": "lan", "start": "100"},
    "cfg01": {
        ".type": "host",
        ".index": 2,
        "mac": NAS.upper(),
        "ip": "192.0.2.50",
        "name": "nas",
        "dns": "1",
        "leasetime": "12h",
    },
    "cfg02": {
        ".type": "host",
        ".index": 3,
        "mac": [TV],
        "ip": "192.0.2.51",
        "name": "tv",
    },
    "cfg03": {
        ".type": "host",
        ".index": 4,
        "mac": f"{LAPTOP_WIFI} {LAPTOP_ETH}",
        "ip": "192.0.2.52",
        "name": "laptop",
    },
}
NETWORK = {
    "lan": {".type": "interface", "ipaddr": "192.0.2.1", "netmask": "255.255.255.0"}
}

# What LuCI also allows: hosts keyed by DUID or name, `ip ignore`, no ip, wildcards
ODD_HOSTS: dict[str, dict[str, Any]] = {
    "cfgduid": {
        ".type": "host",
        ".index": 10,
        "duid": "000100012c6b1f7e00112233445566",
        "ip": "192.0.2.80",
        "name": "v6host",
    },
    "cfgname": {".type": "host", ".index": 11, "name": "printer", "ip": "192.0.2.81"},
    "cfgignore": {
        ".type": "host",
        ".index": 12,
        "mac": "00:11:22:33:44:06",
        "ip": "ignore",
    },
    "cfgnoip": {".type": "host", ".index": 13, "mac": "00:11:22:33:44:07"},
    "cfgwild": {
        ".type": "host",
        ".index": 14,
        "mac": "00:11:22:33:44:*",
        "ip": "192.0.2.82",
    },
}
GUEST_POOL = {".type": "dhcp", ".index": 20, "interface": "guest"}


class FakeRouter:
    """In-memory UCI over the client primitives, with staged and committed state.

    Every operation yields to the event loop, so concurrent actions interleave.
    """

    def __init__(self, sections=None, live=(), network=None):
        self.committed = copy.deepcopy(SECTIONS if sections is None else sections)
        self.staged = copy.deepcopy(self.committed)
        self.live = list(live)
        self.network = NETWORK if network is None else network
        self.log: list[tuple] = []
        self.fail_at: str | None = None
        self.block_at: str | None = None
        self.blocked = asyncio.Event()
        self.reload_fails: set[str] = set()
        self.fail_network_read = False
        self.fail_live = False
        self.revert_delay = 0.0
        self.commit_lost = False  # applied, but the answer never arrives
        self.lock_free_when_reading_live: list[bool] = []
        self.added = 0

    def _enter(self, op: str) -> None:
        if self.fail_at == op:
            raise OpenWrtCommandError(f"{op} exploded")

    async def _block(self, op: str) -> None:
        if self.block_at == op:
            self.blocked.set()
            await asyncio.Event().wait()  # until cancelled

    async def uci_get_all(self, config):
        await asyncio.sleep(0)
        if config == "network":
            if self.fail_network_read:
                raise OpenWrtCommandError("no network")
            return copy.deepcopy(self.network)
        self._enter("read")
        return copy.deepcopy(self.staged)

    async def uci_changes(self, config):
        await asyncio.sleep(0)
        return [] if self.staged == self.committed else [["set", "somebody", "else"]]

    async def uci_add(self, config, section_type, values):
        await asyncio.sleep(0)
        self._enter("add")
        self.added += 1
        sid = f"cfgnew{self.added}"
        self.staged[sid] = {".type": section_type, ".index": 99, **values}
        self.log.append(("add", values))
        return sid

    async def uci_set(self, config, section_id, values):
        await asyncio.sleep(0)
        self._enter("set")
        self.staged[section_id].update(values)
        self.log.append(("set", section_id, values))
        await self._block("set")

    async def uci_delete(self, config, section_id):
        await asyncio.sleep(0)
        self._enter("delete")
        del self.staged[section_id]
        self.log.append(("delete", section_id))

    async def uci_commit(self, config):
        await asyncio.sleep(0)
        self._enter("commit")
        self.committed = copy.deepcopy(self.staged)
        self.log.append(("commit",))
        if self.commit_lost:
            raise OpenWrtCommandError("timed out")

    async def uci_revert(self, config):
        await asyncio.sleep(self.revert_delay)
        self.staged = copy.deepcopy(self.committed)
        self.log.append(("revert",))

    async def service_reload(self, name):
        await asyncio.sleep(0)
        await self._block("reload")
        if name in self.reload_fails:
            raise OpenWrtCommandError(f"{name} would not reload")
        self.log.append(("reload", name))

    async def get_dhcp_leases(self):
        self.lock_free_when_reading_live.append(
            not services_dhcp.entry_lock(self).locked()
        )
        if self.fail_live:
            raise OpenWrtCommandError("no leases")
        return self.live


@pytest.fixture
def router() -> FakeRouter:
    return FakeRouter()


def make_hass(router: FakeRouter, entries: tuple[str, ...] = (ENTRY,)):
    def async_get_entry(entry_id):
        if entry_id not in entries:
            return None
        return SimpleNamespace(
            entry_id=entry_id,
            domain=DOMAIN,
            state=HA_SERVICE.ConfigEntryState.LOADED,
            title="Router",
        )

    return SimpleNamespace(
        data={DOMAIN: {entry: {DATA_CLIENT: router} for entry in entries}},
        config_entries=SimpleNamespace(async_get_entry=async_get_entry),
    )


HANDLERS = {
    "list_static_leases": services_dhcp._handle_list,
    "set_static_lease": services_dhcp._handle_set,
    "add_static_lease": services_dhcp._handle_add,
    "delete_static_lease": services_dhcp._handle_delete,
}


def call_action(router: FakeRouter, action: str, return_response=True, **data):
    """Run an action handler as Home Assistant would, after schema validation."""
    call = SimpleNamespace(
        hass=make_hass(router),
        data={"config_entry_id": ENTRY, **data},
        return_response=return_response,
    )
    return HANDLERS[action](call)


def error_key(exc: pytest.ExceptionInfo) -> str:
    return exc.value.translation_key


def _string(value):
    if not isinstance(value, str):
        raise vol.Invalid("value should be a string")
    return value


def _has_at_least_one_key(*keys):
    def check(data):
        if not any(key in data for key in keys):
            raise vol.Invalid(f"must contain at least one of {keys}")
        return data

    return check


# conftest replaces config_validation with a mock, which validates nothing
def _ensure_list(value):
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


CV = SimpleNamespace(
    string=_string,
    boolean=vol.Boolean(),
    ensure_list=_ensure_list,
    has_at_least_one_key=_has_at_least_one_key,
)


def register() -> dict[str, tuple[Any, SupportsResponse]]:
    """Register the actions and return each one's schema and response support."""
    registered = {}
    with (
        patch.object(services_dhcp, "cv", CV),
        patch.object(
            services_dhcp,
            "async_register_admin_service",
            lambda hass, domain, name, handler, schema, supports_response: (
                registered.update({name: (schema, supports_response)})
            ),
        ),
    ):
        services_dhcp.register_dhcp_services(MagicMock())
    return registered


def test_actions_are_registered_for_admins_with_their_response_support():
    assert {name: response for name, (_, response) in register().items()} == {
        "list_static_leases": SupportsResponse.ONLY,
        "set_static_lease": SupportsResponse.OPTIONAL,
        "add_static_lease": SupportsResponse.OPTIONAL,
        "delete_static_lease": SupportsResponse.NONE,
    }


def test_register_services_registers_the_dhcp_actions(hass):
    with patch("custom_components.openwrt.services.register_dhcp_services") as dhcp:
        register_services(hass)
    dhcp.assert_called_once_with(hass)


SET = {"config_entry_id": ENTRY, "mac": NEW, "ip": "192.0.2.60"}
DELETE = {"config_entry_id": ENTRY, "mac": NEW}


@pytest.mark.parametrize(
    ("action", "data"),
    [
        ("set_static_lease", SET),
        ("set_static_lease", {**SET, "mac": [NEW, TV], "dns": "on"}),
        ("delete_static_lease", DELETE),
        ("delete_static_lease", {**DELETE, "mac": [NEW, TV]}),
        ("delete_static_lease", {"entry_id": ENTRY, "mac": NEW}),
        ("add_static_lease", {"entry_id": ENTRY, "mac": NEW, "ip": "192.0.2.60"}),
    ],
)
def test_the_schemas_accept_one_mac_or_a_list(action, data):
    register()[action][0](data)


@pytest.mark.parametrize(
    ("action", "data"),
    [
        # a UCI id of an anonymous section moves when an earlier section changes
        ("set_static_lease", {**SET, "id": "cfg0e2a1b"}),
        ("delete_static_lease", {**DELETE, "id": "cfg0e2a1b"}),
        ("delete_static_lease", {"config_entry_id": ENTRY}),
        ("set_static_lease", {"config_entry_id": ENTRY, "mac": NEW}),
        ("set_static_lease", {"mac": NEW, "ip": "192.0.2.60"}),
        ("add_static_lease", {"mac": NEW, "ip": "192.0.2.60"}),
        ("add_static_lease", {**SET, "entry_id": ENTRY}),
    ],
)
def test_the_schemas_refuse_what_the_actions_cannot_do(action, data):
    with pytest.raises(vol.Invalid):
        register()[action][0](data)


async def test_list_returns_pool_and_leases_joined_with_the_live_lease():
    router = FakeRouter(
        live=[
            DhcpLease(mac=NAS, ip="192.0.2.50", hostname="nas.lan", expires=1781000000),
            DhcpLease(mac=NAS, ip="fd00::50", type="v6"),
        ]
    )
    result = await call_action(router, "list_static_leases")

    assert result["dhcp"] == {
        "enabled": True,
        "subnet": "192.0.2.0/24",
        "pool_start": "192.0.2.100",
        "pool_end": "192.0.2.249",
    }
    nas, tv, laptop = result["leases"]
    # MAC stored upper case and as a UCI list are both normalised; no section id
    assert nas == {
        "macs": [NAS],
        "ip": "192.0.2.50",
        "name": "nas",
        "dns": True,
        "leasetime": "12h",
        "editable": True,
        "active": {
            "ip": "192.0.2.50",
            "hostname": "nas.lan",
            "expires": 1781000000,
        },
    }
    assert tv["macs"] == [TV] and tv["dns"] is False and tv["active"] is None
    assert laptop["macs"] == [LAPTOP_WIFI, LAPTOP_ETH]


@pytest.mark.parametrize(
    "sections",
    [
        {k: v for k, v in SECTIONS.items() if k != "cfgdns"},
        {**SECTIONS, "lan": {**SECTIONS["lan"], "ignore": "1"}},
    ],
    ids=["no dnsmasq", "lan dhcp ignored"],
)
async def test_list_still_lists_the_leases_when_dhcp_is_not_enabled(sections):
    """`enabled` is informational: another interface may serve DHCP."""
    result = await call_action(FakeRouter(sections), "list_static_leases")
    assert result["dhcp"] == {
        "enabled": False,
        "subnet": None,
        "pool_start": None,
        "pool_end": None,
    }
    assert len(result["leases"]) == 3


@pytest.mark.parametrize(
    ("expires", "epoch"),
    [
        (1781000000, 1781000000),  # dnsmasq lease file, uapi: the epoch
        (3600, 1781003600),  # odhcpd ubus: the seconds left
        (0, None),  # infinite
    ],
)
async def test_list_gives_the_end_of_a_live_lease_as_an_epoch(expires, epoch):
    router = FakeRouter(live=[DhcpLease(mac=NAS, ip="192.0.2.50", expires=expires)])
    with patch.object(services_dhcp.time, "time", return_value=1781000000.0):
        result = await call_action(router, "list_static_leases")
    assert result["leases"][0]["active"]["expires"] == epoch


async def test_list_counts_odhcpd_as_the_dhcp_server_when_it_is_the_main_one():
    sections = {k: v for k, v in SECTIONS.items() if k != "cfgdns"}
    sections["cfgodhcpd"] = {".type": "odhcpd", "maindhcp": "1"}
    assert (await call_action(FakeRouter(sections), "list_static_leases"))["dhcp"][
        "enabled"
    ]


async def test_list_survives_a_failing_network_read_without_a_pool(router):
    router.fail_network_read = True
    result = await call_action(router, "list_static_leases")
    assert result["dhcp"] == {
        "enabled": True,
        "subnet": None,
        "pool_start": None,
        "pool_end": None,
    }
    assert len(result["leases"]) == 3


async def test_set_creates_a_lease_then_commits_and_reloads(router):
    result = await call_action(
        router, "set_static_lease", mac="00-11-22-33-44-05", ip="192.0.2.60", name="cam"
    )

    assert router.log == [
        ("add", {"mac": NEW, "ip": "192.0.2.60", "name": "cam", "dns": "1"}),
        ("commit",),
        ("reload", "dnsmasq"),
    ]
    assert result["lease"]["macs"] == [NEW]
    assert result["lease"]["name"] == "cam"


async def test_set_updates_the_lease_sharing_a_mac_instead_of_adding(router):
    await call_action(router, "set_static_lease", mac=NAS.upper(), ip="192.0.2.70")

    assert router.log[0] == ("set", "cfg01", {"mac": NAS, "ip": "192.0.2.70"})
    assert not any(entry[0] == "add" for entry in router.log)
    # fields left out keep their stored value
    assert router.committed["cfg01"]["name"] == "nas"
    assert router.committed["cfg01"]["leasetime"] == "12h"
