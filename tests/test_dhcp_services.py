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


async def test_set_writes_dns_and_leasetime_when_given(router):
    await call_action(
        router, "set_static_lease", mac=TV, ip="192.0.2.51", dns=True, leasetime="1d"
    )
    assert router.log[0][2] == {
        "mac": TV,
        "ip": "192.0.2.51",
        "dns": "1",
        "leasetime": "1d",
    }


async def test_the_given_macs_are_the_complete_set_of_the_lease(router):
    await call_action(router, "set_static_lease", mac=LAPTOP_ETH, ip="192.0.2.52")
    assert router.committed["cfg03"]["mac"] == LAPTOP_ETH

    await call_action(router, "set_static_lease", mac=[NAS, NEW], ip="192.0.2.50")
    assert router.committed["cfg01"]["mac"] == f"{NAS} {NEW}"


async def test_set_without_a_difference_neither_commits_nor_reloads(router):
    result = await call_action(
        router, "set_static_lease", mac=NAS.upper(), ip="192.0.2.50", name="nas"
    )
    assert router.log == []
    assert result["lease"]["ip"] == "192.0.2.50"


async def test_set_cleans_up_the_inputs_it_writes(router):
    await call_action(
        router,
        "set_static_lease",
        mac=f" {NEW.upper()}\n",
        ip=" 192.0.2.60\n",
        name="cam\n",
        leasetime="12h\n",
    )
    assert router.log[0] == (
        "add",
        {
            "mac": NEW,
            "ip": "192.0.2.60",
            "name": "cam",
            "dns": "1",
            "leasetime": "12h",
        },
    )


@pytest.mark.parametrize(
    ("pattern", "value"),
    [
        (services_dhcp._MAC, f"{NEW}\n"),
        (services_dhcp._HOSTNAME, "nas\n"),
        (services_dhcp._LEASETIME, "12h\n"),
        (services_dhcp._LEASETIME, "١٢h"),  # Arabic-Indic digits
    ],
)
def test_the_patterns_match_the_whole_value_with_ascii_digits_only(pattern, value):
    assert pattern.fullmatch(value) is None


@pytest.mark.parametrize(
    ("data", "key"),
    [
        ({"mac": "nope", "ip": "192.0.2.60"}, "invalid_mac"),
        ({"mac": f"{NEW}\n{TV}", "ip": "192.0.2.60"}, "invalid_mac"),
        ({"mac": NEW, "ip": "192.0.2.256"}, "invalid_ip"),
        ({"mac": NEW, "ip": "fd00::1"}, "invalid_ip"),
        ({"mac": NEW, "ip": "0.0.0.0"}, "invalid_ip"),
        ({"mac": NEW, "ip": "127.0.0.1"}, "invalid_ip"),
        ({"mac": NEW, "ip": "224.0.0.1"}, "invalid_ip"),
        ({"mac": NEW, "ip": "169.254.1.1"}, "invalid_ip"),
        ({"mac": NEW, "ip": "255.255.255.255"}, "invalid_ip"),
        ({"mac": NEW, "ip": "192.0.2.60", "name": "a_b"}, "invalid_hostname"),
        ({"mac": NEW, "ip": "192.0.2.60", "name": "-a"}, "invalid_hostname"),
        ({"mac": NEW, "ip": "192.0.2.60", "name": "a\nb"}, "invalid_hostname"),
        (
            {"mac": NEW, "ip": "192.0.2.60", "leasetime": "12 hours"},
            "invalid_leasetime",
        ),
        ({"mac": NEW, "ip": "192.0.2.60", "leasetime": "١٢h"}, "invalid_leasetime"),
        # the IP of another lease
        ({"mac": NEW, "ip": "192.0.2.50"}, "ip_in_use"),
        # a MAC set that reaches into two leases
        ({"mac": [NAS, TV], "ip": "192.0.2.60"}, "mac_in_use"),
    ],
)
async def test_set_rejects_a_user_mistake_before_touching_the_router(router, data, key):
    with pytest.raises(ServiceValidationError) as exc:
        await call_action(router, "set_static_lease", **data)
    assert error_key(exc) == key
    assert router.log == []


async def test_a_lease_may_keep_its_own_ip_and_mac(router):
    await call_action(router, "set_static_lease", mac=NAS, ip="192.0.2.50", dns=False)
    assert ("commit",) in router.log


async def test_concurrent_sets_of_one_ip_write_only_once(router):
    """The second action reads after the first committed, so it sees the clash."""
    results = await asyncio.gather(
        call_action(router, "set_static_lease", mac=NEW, ip="192.0.2.60"),
        call_action(router, "set_static_lease", mac=LAPTOP_ETH, ip="192.0.2.60"),
        return_exceptions=True,
    )
    failed = [r for r in results if isinstance(r, BaseException)]
    assert [f.translation_key for f in failed] == ["ip_in_use"]
    assert [entry[0] for entry in router.log] == ["add", "commit", "reload"]


async def test_set_refuses_to_publish_somebody_elses_staged_changes(router):
    router.staged["cfgluci"] = {".type": "host", "mac": NEW, "ip": "192.0.2.99"}
    with pytest.raises(ServiceValidationError) as exc:
        await call_action(router, "set_static_lease", mac=TV, ip="192.0.2.70")

    assert error_key(exc) == "staged_changes"
    # no write, and no revert that would throw the other edit away
    assert router.log == []
    assert "cfgluci" in router.staged


async def test_set_reverts_and_does_not_reload_when_a_change_fails(router):
    router.fail_at = "set"
    with pytest.raises(HomeAssistantError) as exc:
        await call_action(router, "set_static_lease", mac=NAS, ip="192.0.2.70")

    assert error_key(exc) == "router_error"
    assert "set exploded" in exc.value.translation_placeholders["error"]
    assert router.log == [("revert",)]


async def test_set_reverts_when_the_commit_fails(router):
    router.fail_at = "commit"
    with pytest.raises(HomeAssistantError):
        await call_action(router, "set_static_lease", mac=NAS, ip="192.0.2.70")
    assert router.log[-1] == ("revert",)
    assert ("reload", "dnsmasq") not in router.log


async def test_cancelling_a_set_reverts_the_staged_change(router):
    router.block_at = "set"
    task = asyncio.create_task(
        call_action(router, "set_static_lease", mac=NAS, ip="192.0.2.70")
    )
    await router.blocked.wait()
    assert router.staged != router.committed

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert router.staged == router.committed
    assert router.log[-1] == ("revert",)
    assert ("commit",) not in router.log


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


async def test_list_does_not_guess_a_subnet_without_a_netmask():
    network = {"lan": {".type": "interface", "ipaddr": "192.0.2.1"}}
    result = await call_action(FakeRouter(network=network), "list_static_leases")
    assert result["dhcp"]["subnet"] is None


async def test_set_writes_a_mac_given_twice_once(router):
    await call_action(
        router, "set_static_lease", mac=[NEW, NEW.upper()], ip="192.0.2.60"
    )
    assert router.log[0][1]["mac"] == NEW


async def test_the_order_of_the_macs_is_no_difference(router):
    await call_action(
        router, "set_static_lease", mac=[LAPTOP_ETH, LAPTOP_WIFI], ip="192.0.2.52"
    )
    assert router.log == []


async def test_the_deprecated_entry_id_field_is_still_accepted_and_logged(
    router, caplog
):
    call = SimpleNamespace(
        hass=make_hass(router), data={"entry_id": ENTRY}, return_response=True
    )
    result = await services_dhcp._handle_list(call)
    assert len(result["leases"]) == 3
    assert "entry_id field is deprecated" in caplog.text


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1", True),
        ("true", True),
        ("on", True),
        ("0", False),
        ("off", False),
        (None, False),
    ],
)
def test_static_lease_dns_accepts_openwrt_boolean_spellings(
    raw: Any, expected: bool
) -> None:
    """dnsmasq reads `option dns 'true'` as enabled, so the lease must too."""
    from custom_components.openwrt.api.models import StaticLease

    values = {"mac": "02:00:00:00:00:91", "ip": "192.0.2.91"}
    if raw is not None:
        values["dns"] = raw

    assert StaticLease.from_uci(values).dns is expected


@pytest.mark.parametrize(
    ("raw", "expected"), [("1", True), ("true", True), ("0", False), ("", False)]
)
def test_odhcpd_main_accepts_openwrt_boolean_spellings(
    raw: str, expected: bool
) -> None:
    """odhcpd reads `maindhcp 'true'` as enabled."""
    sections = {"odhcpd": {".type": "odhcpd", "maindhcp": raw}}

    assert services_dhcp._odhcpd_main(sections) is expected
