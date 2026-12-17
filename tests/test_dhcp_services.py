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


class FakeRouter:
    """In-memory UCI over the client primitives, with staged and committed state.

    Every operation yields to the event loop, so concurrent actions interleave.
    """

    def __init__(self, sections=None, live=()):
        self.committed = copy.deepcopy(SECTIONS if sections is None else sections)
        self.staged = copy.deepcopy(self.committed)
        self.live = list(live)
        self.log: list[tuple] = []
        self.fail_at: str | None = None
        self.block_at: str | None = None
        self.blocked = asyncio.Event()
        self.reload_fails: set[str] = set()
        self.fail_network_read = False
        self.fail_after_commit = False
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
            return copy.deepcopy(NETWORK)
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
        self.fail_at = "read" if self.fail_after_commit else self.fail_at

    async def uci_revert(self, config):
        self.staged = copy.deepcopy(self.committed)
        self.log.append(("revert",))

    async def service_reload(self, name):
        await asyncio.sleep(0)
        if name in self.reload_fails:
            raise OpenWrtCommandError(f"{name} would not reload")
        self.log.append(("reload", name))

    async def get_dhcp_leases(self):
        if self.fail_at == "read":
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


def register() -> dict[str, tuple[Any, SupportsResponse]]:
    """Register the actions and return each one's schema and response support."""
    registered = {}
    with patch.object(
        services_dhcp,
        "async_register_admin_service",
        lambda hass, domain, name, handler, schema, supports_response: (
            registered.update({name: (schema, supports_response)})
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


@pytest.mark.parametrize("action", ["set_static_lease", "delete_static_lease"])
def test_the_actions_no_longer_take_a_lease_id(action):
    """A UCI id of an anonymous section moves when an earlier section changes."""
    schema = register()[action][0]
    data = {"config_entry_id": ENTRY, "mac": NEW, "ip": "192.0.2.60"}
    if action == "delete_static_lease":
        data.pop("ip")
    schema(data)
    with pytest.raises(vol.Invalid):
        schema({**data, "id": "cfg0e2a1b"})


def test_delete_requires_a_mac():
    with pytest.raises(vol.Invalid):
        register()["delete_static_lease"][0]({"config_entry_id": ENTRY})


async def test_list_returns_pool_and_leases_joined_with_the_live_lease():
    router = FakeRouter(
        live=[
            DhcpLease(mac=NAS, ip="192.0.2.50", hostname="nas.lan", expires=1000),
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
        "active": {"ip": "192.0.2.50", "hostname": "nas.lan", "expires": 1000},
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
async def test_list_on_a_router_without_dhcp_is_empty_not_an_error(sections):
    result = await call_action(FakeRouter(sections), "list_static_leases")
    assert result == {
        "dhcp": {
            "enabled": False,
            "subnet": None,
            "pool_start": None,
            "pool_end": None,
        },
        "leases": [],
    }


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
        ("add", {"mac": NEW, "ip": "192.0.2.60", "name": "cam"}),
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
        {"mac": NEW, "ip": "192.0.2.60", "name": "cam", "leasetime": "12h"},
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


async def test_reload_falls_back_to_odhcpd(router):
    router.reload_fails = {"dnsmasq"}
    await call_action(router, "set_static_lease", mac=NAS, ip="192.0.2.70")
    assert router.log[-2:] == [("commit",), ("reload", "odhcpd")]


async def test_set_reports_a_reload_that_fails_everywhere_after_the_commit(router):
    router.reload_fails = {"dnsmasq", "odhcpd"}
    with pytest.raises(HomeAssistantError) as exc:
        await call_action(router, "set_static_lease", mac=NAS, ip="192.0.2.70")
    assert error_key(exc) == "reload_failed"
    assert "dnsmasq would not reload" in exc.value.translation_placeholders["error"]
    assert router.committed["cfg01"]["ip"] == "192.0.2.70"
    assert ("revert",) not in router.log


async def test_set_returns_the_written_lease_when_the_read_back_fails(router):
    router.fail_after_commit = True
    result = await call_action(router, "set_static_lease", mac=NEW, ip="192.0.2.60")
    assert result == {
        "lease": {
            "macs": [NEW],
            "ip": "192.0.2.60",
            "name": "",
            "dns": False,
            "leasetime": None,
            "active": None,
        }
    }


async def test_set_without_a_response_does_not_read_the_router_back(router):
    router.fail_after_commit = True
    assert (
        await call_action(
            router, "set_static_lease", return_response=False, mac=NEW, ip="192.0.2.60"
        )
        is None
    )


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
