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


async def test_cancelling_twice_still_reverts(router):
    """The revert is shielded: a second cancellation does not cut it short."""
    router.block_at = "set"
    router.revert_delay = 0.05
    task = asyncio.create_task(
        call_action(router, "set_static_lease", mac=NAS, ip="192.0.2.70")
    )
    await router.blocked.wait()
    task.cancel()
    await asyncio.sleep(0.01)  # the revert is under way
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await asyncio.sleep(0.1)

    assert router.staged == router.committed


ODHCPD_MAIN = {**SECTIONS, "cfgodhcpd": {".type": "odhcpd", "maindhcp": "1"}}


@pytest.mark.parametrize(
    ("sections", "services"),
    [
        (SECTIONS, ["dnsmasq"]),
        # dnsmasq serves the names of the leases (dns=1) even then
        (ODHCPD_MAIN, ["odhcpd", "dnsmasq"]),
        (
            {**SECTIONS, "cfgodhcpd": {".type": "odhcpd", "maindhcp": "0"}},
            ["dnsmasq"],
        ),
    ],
    ids=["dnsmasq", "odhcpd main", "odhcpd not main"],
)
async def test_the_reload_goes_to_the_services_that_serve_the_leases(
    sections, services
):
    router = FakeRouter(sections)
    await call_action(router, "set_static_lease", mac=NAS, ip="192.0.2.70")
    assert [e[1] for e in router.log if e[0] == "reload"] == services


async def test_a_reload_that_failed_halfway_is_retried_from_where_it_stopped():
    router = FakeRouter(ODHCPD_MAIN)
    router.reload_fails = {"dnsmasq"}
    with pytest.raises(HomeAssistantError):
        await call_action(router, "set_static_lease", mac=NAS, ip="192.0.2.70")
    router.log.clear()
    router.reload_fails = set()

    await call_action(router, "set_static_lease", mac=NAS, ip="192.0.2.70")
    assert router.log == [("reload", "dnsmasq")]  # odhcpd was done


async def test_a_first_service_that_fails_keeps_the_rest_pending():
    router = FakeRouter(ODHCPD_MAIN)
    router.reload_fails = {"odhcpd"}
    with pytest.raises(HomeAssistantError):
        await call_action(router, "set_static_lease", mac=NAS, ip="192.0.2.70")
    router.log.clear()
    router.reload_fails = set()

    await call_action(router, "set_static_lease", mac=NAS, ip="192.0.2.70")
    assert router.log == [("reload", "odhcpd"), ("reload", "dnsmasq")]


async def test_a_reload_cancelled_halfway_is_retried(router):
    router.block_at = "reload"
    task = asyncio.create_task(
        call_action(router, "set_static_lease", mac=NAS, ip="192.0.2.70")
    )
    await router.blocked.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    router.block_at = None
    router.log.clear()

    await call_action(router, "set_static_lease", mac=NAS, ip="192.0.2.70")
    assert router.log == [("reload", "dnsmasq")]  # the commit stands, only the reload


async def test_a_commit_that_may_have_gone_through_arms_the_reload(router):
    router.commit_lost = True
    with pytest.raises(HomeAssistantError):
        await call_action(router, "set_static_lease", mac=NAS, ip="192.0.2.70")
    assert router.committed["cfg01"]["ip"] == "192.0.2.70"  # applied after all
    router.commit_lost = False
    router.log.clear()

    await call_action(router, "set_static_lease", mac=NAS, ip="192.0.2.70")
    assert router.log == [("reload", "dnsmasq")]


async def test_a_failed_reload_keeps_the_commit_and_does_not_try_another_server(router):
    router.reload_fails = {"dnsmasq"}
    with pytest.raises(HomeAssistantError) as exc:
        await call_action(router, "set_static_lease", mac=NAS, ip="192.0.2.70")

    assert error_key(exc) == "reload_failed"
    assert "dnsmasq would not reload" in exc.value.translation_placeholders["error"]
    assert router.committed["cfg01"]["ip"] == "192.0.2.70"
    assert router.log[-1] == ("commit",)  # no odhcpd reload, no revert


@pytest.mark.parametrize(
    ("action", "data"),
    [
        ("set_static_lease", {"mac": NAS, "ip": "192.0.2.70"}),  # changes nothing
        ("delete_static_lease", {"mac": "00:11:22:33:44:99"}),  # finds nothing
    ],
    ids=["no-op set", "delete of nothing"],
)
async def test_a_retry_after_a_failed_reload_reloads_again(router, action, data):
    router.reload_fails = {"dnsmasq"}
    with pytest.raises(HomeAssistantError):
        await call_action(router, "set_static_lease", mac=NAS, ip="192.0.2.70")
    router.log.clear()

    # still failing: reported again, and the commit made earlier stays
    with pytest.raises(HomeAssistantError) as exc:
        await call_action(router, action, **data)
    assert error_key(exc) == "reload_failed"

    router.reload_fails = set()
    await call_action(router, action, **data)
    assert router.log == [("reload", "dnsmasq")]

    # reloaded: the next no-op has nothing left to do
    router.log.clear()
    await call_action(router, action, **data)
    assert router.log == []


async def test_deleting_the_entry_that_breaks_the_reload_recovers(router):
    router.reload_fails = {"dnsmasq"}
    with pytest.raises(HomeAssistantError):
        await call_action(router, "set_static_lease", mac=NEW, ip="192.0.2.60")
    router.log.clear()

    router.reload_fails = set()  # the reload works again without that entry
    await call_action(router, "delete_static_lease", mac=NEW)

    assert router.log == [("delete", "cfgnew1"), ("commit",), ("reload", "dnsmasq")]
    router.log.clear()
    await call_action(router, "delete_static_lease", mac=NEW)
    assert router.log == []  # that reload settled the earlier failure


async def test_staged_changes_make_set_refuse_even_when_it_would_be_a_no_op(router):
    """The read shows a LuCI edit as saved: set must not mistake it for the state."""
    router.staged["cfg01"]["ip"] = "192.0.2.70"
    with pytest.raises(ServiceValidationError) as exc:
        await call_action(router, "set_static_lease", mac=NAS, ip="192.0.2.70")
    assert error_key(exc) == "staged_changes"
    assert router.log == []


async def test_staged_changes_make_delete_refuse_even_when_nothing_is_left(router):
    del router.staged["cfg01"]  # a delete that LuCI has not saved yet
    with pytest.raises(ServiceValidationError) as exc:
        await call_action(router, "delete_static_lease", mac=NAS)
    assert error_key(exc) == "staged_changes"
    assert router.log == []
