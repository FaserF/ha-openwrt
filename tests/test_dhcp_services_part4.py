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
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from custom_components.openwrt import services_dhcp
from custom_components.openwrt.api.base import OpenWrtCommandError
from custom_components.openwrt.api.models import DhcpLease
from custom_components.openwrt.const import DATA_CLIENT, DOMAIN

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


async def test_set_returns_the_saved_lease_with_its_live_lease(router):
    router.live = [DhcpLease(mac=NEW, ip="192.0.2.60", expires=1781000000)]
    result = await call_action(router, "set_static_lease", mac=NEW, ip="192.0.2.60")
    assert result["lease"] == {
        "macs": [NEW],
        "ip": "192.0.2.60",
        "name": "",
        "dns": False,
        "leasetime": None,
        "editable": True,
        "active": {"ip": "192.0.2.60", "hostname": "", "expires": 1781000000},
    }


async def test_set_returns_the_saved_lease_when_the_live_leases_cannot_be_read(router):
    router.fail_live = True
    result = await call_action(router, "set_static_lease", mac=NEW, ip="192.0.2.60")
    assert result["lease"]["macs"] == [NEW]
    assert result["lease"]["active"] is None


async def test_set_without_a_response_does_not_look_for_live_leases(router):
    router.fail_live = True
    assert (
        await call_action(
            router, "set_static_lease", return_response=False, mac=NEW, ip="192.0.2.60"
        )
        is None
    )


@pytest.mark.parametrize("action", ["set_static_lease", "delete_static_lease"])
async def test_an_empty_mac_list_is_refused(router, action):
    with pytest.raises(ServiceValidationError) as exc:
        await call_action(router, action, mac=[], ip="192.0.2.60")
    assert error_key(exc) == "no_mac"
    assert router.log == []


async def test_add_static_lease_is_a_deprecated_set_that_takes_entry_id(router, caplog):
    call = SimpleNamespace(
        hass=make_hass(router),
        data={"entry_id": ENTRY, "mac": NAS, "ip": "192.0.2.70", "name": "nas"},
        return_response=False,
    )
    await services_dhcp._handle_add(call)

    assert router.log[0] == (
        "set",
        "cfg01",
        {"mac": NAS, "ip": "192.0.2.70", "name": "nas"},
    )
    assert "deprecated" in caplog.text


async def test_delete_removes_every_lease_sharing_a_mac(router):
    await call_action(router, "delete_static_lease", mac=[NAS, LAPTOP_WIFI])

    assert router.log == [
        ("delete", "cfg01"),
        ("delete", "cfg03"),
        ("commit",),
        ("reload", "dnsmasq"),
    ]
    assert list(router.committed) == ["cfgdns", "lan", "cfg02"]


async def test_delete_of_a_mac_without_a_lease_is_a_no_op(router):
    await call_action(router, "delete_static_lease", mac="00:11:22:33:44:99")
    assert router.log == []


async def test_delete_reverts_when_a_change_fails(router):
    router.fail_at = "delete"
    with pytest.raises(HomeAssistantError):
        await call_action(router, "delete_static_lease", mac=NAS)
    assert router.log == [("revert",)]
    assert "cfg01" in router.committed


async def test_delete_refuses_while_somebody_has_staged_changes(router):
    router.staged["cfgluci"] = {".type": "host"}
    with pytest.raises(ServiceValidationError) as exc:
        await call_action(router, "delete_static_lease", mac=NAS)
    assert error_key(exc) == "staged_changes"
    assert router.log == []


async def test_an_unknown_config_entry_is_a_translated_user_error(router):
    call = SimpleNamespace(
        hass=make_hass(router),
        data={"config_entry_id": "nope"},
        return_response=True,
    )
    with pytest.raises(HA_SERVICE.ServiceValidationError) as exc:
        await services_dhcp._handle_list(call)
    assert exc.value.translation_key == "service_config_entry_not_found"


async def test_list_copes_with_hosts_that_are_not_plain_mac_reservations():
    router = FakeRouter({**SECTIONS, **ODD_HOSTS})
    result = await call_action(router, "list_static_leases")

    odd = [(i["macs"], i["ip"], i["editable"]) for i in result["leases"][3:]]
    assert odd == [
        ([], "192.0.2.80", False),  # DUID only
        ([], "192.0.2.81", False),  # name only
        (["00:11:22:33:44:06"], "ignore", True),
        (["00:11:22:33:44:07"], "", True),  # no ip
        (["00:11:22:33:44:*"], "192.0.2.82", False),  # wildcard
    ]


async def test_set_never_matches_or_changes_a_host_without_a_mac():
    router = FakeRouter({**SECTIONS, **ODD_HOSTS})
    await call_action(
        router, "set_static_lease", mac=NEW, ip="192.0.2.90", name="printer"
    )

    assert router.log[0][0] == "add"
    assert router.committed["cfgname"] == ODD_HOSTS["cfgname"]
    assert router.committed["cfgduid"] == ODD_HOSTS["cfgduid"]


async def test_the_ip_of_a_host_without_a_mac_is_still_taken():
    router = FakeRouter({**SECTIONS, **ODD_HOSTS})
    with pytest.raises(ServiceValidationError) as exc:
        await call_action(router, "set_static_lease", mac=NEW, ip="192.0.2.80")
    assert error_key(exc) == "ip_in_use"


async def test_delete_by_mac_leaves_hosts_without_one_alone():
    router = FakeRouter({**SECTIONS, **ODD_HOSTS})
    await call_action(router, "delete_static_lease", mac=NEW)
    assert router.log == []


DUPLICATE = {"cfgdup": {".type": "host", ".index": 20, "mac": NAS, "ip": "192.0.2.90"}}


async def test_set_of_a_mac_that_is_in_two_hosts_is_refused():
    router = FakeRouter({**SECTIONS, **DUPLICATE})
    with pytest.raises(ServiceValidationError) as exc:
        await call_action(router, "set_static_lease", mac=NAS, ip="192.0.2.50")
    assert error_key(exc) == "mac_in_use"
    assert router.log == []


async def test_delete_of_a_mac_that_is_in_two_hosts_is_refused_not_guessed():
    router = FakeRouter({**SECTIONS, **DUPLICATE})
    with pytest.raises(ServiceValidationError) as exc:
        await call_action(router, "delete_static_lease", mac=[TV, NAS])
    assert error_key(exc) == "mac_in_several_leases"
    assert router.log == []
