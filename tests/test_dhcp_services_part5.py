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
from homeassistant.exceptions import ServiceValidationError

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


@pytest.mark.parametrize(("dns", "written"), [(None, "1"), (True, "1"), (False, "0")])
async def test_a_new_lease_with_a_name_is_published_in_dns_unless_told_not_to(
    router, dns, written
):
    extra = {} if dns is None else {"dns": dns}
    await call_action(
        router, "set_static_lease", mac=NEW, ip="192.0.2.60", name="cam", **extra
    )
    assert router.log[0][1]["dns"] == written


async def test_a_new_lease_without_a_name_is_not_published_in_dns(router):
    await call_action(router, "set_static_lease", mac=NEW, ip="192.0.2.60")
    assert "dns" not in router.log[0][1]


async def test_an_edit_keeps_the_stored_dns_when_it_is_not_given(router):
    await call_action(router, "set_static_lease", mac=TV, ip="192.0.2.51", name="tv2")
    assert router.log[0] == (
        "set",
        "cfg02",
        {"mac": TV, "ip": "192.0.2.51", "name": "tv2"},
    )
    assert "dns" not in router.committed["cfg02"]


OUTSIDE = "198.51.100.5"
GUEST_NETWORK = {
    **NETWORK,
    "guest": {".type": "interface", "ipaddr": ["203.0.113.1/24"]},
}


async def test_set_refuses_an_ip_outside_every_dhcp_pool(router):
    with pytest.raises(ServiceValidationError) as exc:
        await call_action(router, "set_static_lease", mac=NEW, ip=OUTSIDE)
    assert error_key(exc) == "ip_outside_pools"
    assert router.log == []


async def test_set_accepts_an_ip_in_the_network_of_any_enabled_pool():
    router = FakeRouter({**SECTIONS, "guest": GUEST_POOL}, network=GUEST_NETWORK)
    await call_action(router, "set_static_lease", mac=NEW, ip="203.0.113.5")
    assert ("commit",) in router.log

    with pytest.raises(ServiceValidationError) as exc:
        await call_action(router, "set_static_lease", mac=TV, ip=OUTSIDE)
    assert error_key(exc) == "ip_outside_pools"


@pytest.mark.parametrize(
    "setup",
    [
        {"sections": {k: v for k, v in SECTIONS.items() if k != "lan"}},  # no pool
        {"sections": {**SECTIONS, "lan": {**SECTIONS["lan"], "ignore": "1"}}},
        {  # a pool whose network is unknown: its interface gets its address by DHCP
            "sections": {**SECTIONS, "guest": GUEST_POOL},
            "network": {**NETWORK, "guest": {".type": "interface", "proto": "dhcp"}},
        },
        {"sections": {**SECTIONS, "guest": GUEST_POOL}},  # no such interface
        {"fail_network_read": True},
    ],
    ids=["no pool", "pool ignored", "dhcp interface", "no interface", "no network"],
)
async def test_the_pool_check_never_blocks_on_missing_information(setup):
    router = FakeRouter(setup.get("sections"), network=setup.get("network"))
    router.fail_network_read = setup.get("fail_network_read", False)
    await call_action(router, "set_static_lease", mac=NEW, ip=OUTSIDE)
    assert ("commit",) in router.log


async def test_a_reservation_outside_the_pools_can_be_edited_without_moving_it():
    sections = {
        **SECTIONS,
        "cfg02": {**SECTIONS["cfg02"], "ip": OUTSIDE},
    }
    router = FakeRouter(sections)
    await call_action(router, "set_static_lease", mac=TV, ip=OUTSIDE, name="tv2")
    assert router.committed["cfg02"]["name"] == "tv2"


async def test_list_reads_the_lan_subnet_from_a_cidr_list():
    network = {"lan": {".type": "interface", "ipaddr": ["192.0.2.1/24"]}}
    result = await call_action(FakeRouter(network=network), "list_static_leases")
    assert result["dhcp"]["subnet"] == "192.0.2.0/24"


@pytest.mark.parametrize(
    "name", ["nas", "my.pc", "_nas", "A1", "a" * 63, ".".join(["a" * 63] * 3 + ["b"])]
)
async def test_set_accepts_the_hostnames_luci_accepts(router, name):
    await call_action(router, "set_static_lease", mac=NEW, ip="192.0.2.60", name=name)
    assert router.log[0][1]["name"] == name


@pytest.mark.parametrize(
    "name",
    [
        "a..b",
        "*.pc",
        "pc.",
        ".pc",
        "a b",
        "-a",
        "a-",
        "a" * 64,
        ".".join(["a" * 63] * 4),
    ],
)
async def test_set_rejects_what_is_not_a_hostname(router, name):
    with pytest.raises(ServiceValidationError) as exc:
        await call_action(
            router, "set_static_lease", mac=NEW, ip="192.0.2.60", name=name
        )
    assert error_key(exc) == "invalid_hostname"
    assert router.log == []


@pytest.mark.parametrize(
    "name", ["ignore", "IGNORE", "infinite", "12h", "30", "7d", "45M", "192.0.2.5"]
)
async def test_set_rejects_a_hostname_dnsmasq_would_read_as_something_else(
    router, name
):
    with pytest.raises(ServiceValidationError) as exc:
        await call_action(
            router, "set_static_lease", mac=NEW, ip="192.0.2.60", name=name
        )
    assert error_key(exc) == "reserved_hostname"
    assert router.log == []


MIXED = {
    "cfgmixed": {
        ".type": "host",
        ".index": 30,
        "mac": "00:11:22:33:44:55 00:11:22:*:*:*",
        "ip": "192.0.2.95",
    }
}


async def test_set_does_not_rewrite_a_host_that_is_not_editable():
    router = FakeRouter({**SECTIONS, **MIXED})
    with pytest.raises(ServiceValidationError) as exc:
        await call_action(
            router, "set_static_lease", mac="00:11:22:33:44:55", ip="192.0.2.96"
        )
    assert error_key(exc) == "lease_not_editable"
    assert router.log == []


async def test_delete_does_not_remove_a_host_that_is_not_editable():
    router = FakeRouter({**SECTIONS, **MIXED})
    with pytest.raises(ServiceValidationError) as exc:
        await call_action(router, "delete_static_lease", mac="00:11:22:33:44:55")
    assert error_key(exc) == "lease_not_editable"
    assert router.log == []


async def test_set_reads_the_live_lease_once_the_lock_is_free(router):
    await call_action(router, "set_static_lease", mac=NEW, ip="192.0.2.60")
    assert router.lock_free_when_reading_live == [True]
