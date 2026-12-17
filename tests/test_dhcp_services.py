"""Tests for the OpenWrt static DHCP lease actions."""

import copy
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.core import SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from custom_components.openwrt import services_dhcp
from custom_components.openwrt.api.base import OpenWrtCommandError
from custom_components.openwrt.api.models import DhcpLease
from custom_components.openwrt.const import DATA_CLIENT, DOMAIN

ENTRY = "entry1"
NAS = "aa:bb:cc:dd:ee:01"
TV = "aa:bb:cc:dd:ee:02"
LAPTOP_WIFI = "aa:bb:cc:dd:ee:03"
LAPTOP_ETH = "aa:bb:cc:dd:ee:04"

SECTIONS: dict[str, dict[str, Any]] = {
    "cfgdns": {".type": "dnsmasq", ".index": 0},
    "lan": {".type": "dhcp", ".index": 1, "interface": "lan", "start": "100"},
    "cfg01": {
        ".type": "host",
        ".index": 2,
        "mac": NAS.upper(),
        "ip": "192.168.1.50",
        "name": "nas",
        "dns": "1",
        "leasetime": "12h",
    },
    "cfg02": {
        ".type": "host",
        ".index": 3,
        "mac": [TV],
        "ip": "192.168.1.51",
        "name": "tv",
    },
    "cfg03": {
        ".type": "host",
        ".index": 4,
        "mac": f"{LAPTOP_WIFI} {LAPTOP_ETH}",
        "ip": "192.168.1.52",
        "name": "laptop",
    },
}
NETWORK = {
    "lan": {".type": "interface", "ipaddr": "192.168.1.1", "netmask": "255.255.255.0"}
}


class FakeRouter:
    """In-memory UCI over the client primitives, with staged and committed state."""

    def __init__(self, sections=None, live=()):
        self.committed = copy.deepcopy(SECTIONS if sections is None else sections)
        self.staged = copy.deepcopy(self.committed)
        self.live = list(live)
        self.log: list[tuple] = []
        self.fail_at: str | None = None
        self.added = 0

    def _maybe_fail(self, op: str) -> None:
        if self.fail_at == op:
            raise OpenWrtCommandError(f"{op} exploded")

    async def uci_get_all(self, config):
        return copy.deepcopy(NETWORK if config == "network" else self.staged)

    async def uci_add(self, config, section_type, values):
        self._maybe_fail("add")
        self.added += 1
        sid = f"cfgnew{self.added}"
        self.staged[sid] = {".type": section_type, ".index": 99, **values}
        self.log.append(("add", values))
        return sid

    async def uci_set(self, config, section_id, values):
        self._maybe_fail("set")
        self.staged[section_id].update(values)
        self.log.append(("set", section_id, values))

    async def uci_delete(self, config, section_id):
        self._maybe_fail("delete")
        del self.staged[section_id]
        self.log.append(("delete", section_id))

    async def uci_commit(self, config):
        self._maybe_fail("commit")
        self.committed = copy.deepcopy(self.staged)
        self.log.append(("commit",))

    async def uci_revert(self, config):
        self.staged = copy.deepcopy(self.committed)
        self.log.append(("revert",))

    async def service_reload(self, name):
        self._maybe_fail("reload")
        self.log.append(("reload", name))

    async def get_dhcp_leases(self):
        return self.live


@pytest.fixture
def router() -> FakeRouter:
    return FakeRouter()


def call_action(router: FakeRouter, action: str, return_response=True, **data):
    """Run an action handler as Home Assistant would, after schema validation."""
    handler = {
        "list_static_leases": services_dhcp._handle_list,
        "set_static_lease": services_dhcp._handle_set,
        "add_static_lease": services_dhcp._handle_add,
        "delete_static_lease": services_dhcp._handle_delete,
    }[action]
    hass = SimpleNamespace(data={DOMAIN: {ENTRY: {DATA_CLIENT: router}}})
    call = SimpleNamespace(
        hass=hass,
        data={"config_entry_id": ENTRY, **data},
        return_response=return_response,
    )
    return handler(call)


def error_key(exc: pytest.ExceptionInfo) -> str:
    return exc.value.translation_key


def test_actions_are_registered_for_admins_with_their_response_support():
    registered = {}
    with patch.object(
        services_dhcp,
        "async_register_admin_service",
        lambda hass, domain, name, handler, schema, supports_response: (
            registered.update({name: supports_response})
        ),
    ):
        services_dhcp.register_dhcp_services(MagicMock())
    assert registered == {
        "list_static_leases": SupportsResponse.ONLY,
        "set_static_lease": SupportsResponse.OPTIONAL,
        "add_static_lease": SupportsResponse.OPTIONAL,
        "delete_static_lease": SupportsResponse.NONE,
    }


async def test_list_returns_pool_and_leases_joined_with_the_live_lease():
    router = FakeRouter(
        live=[
            DhcpLease(mac=NAS, ip="192.168.1.50", hostname="nas.lan", expires=1000),
            DhcpLease(mac=NAS, ip="fd00::50", type="v6"),
        ]
    )
    result = await call_action(router, "list_static_leases")

    assert result["dhcp"] == {
        "enabled": True,
        "subnet": "192.168.1.0/24",
        "pool_start": "192.168.1.100",
        "pool_end": "192.168.1.249",
    }
    nas, tv, laptop = result["leases"]
    # MAC stored upper case and as a UCI list are both normalised
    assert nas == {
        "id": "cfg01",
        "macs": [NAS],
        "ip": "192.168.1.50",
        "hostname": "nas",
        "dns": True,
        "leasetime": "12h",
        "active": {"ip": "192.168.1.50", "hostname": "nas.lan", "expires": 1000},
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


async def test_set_creates_a_lease_then_commits_and_reloads(router):
    result = await call_action(
        router,
        "set_static_lease",
        mac="AA-BB-CC-DD-EE-05",
        ip="192.168.1.60",
        name="cam",
    )

    assert router.log == [
        ("add", {"mac": "aa:bb:cc:dd:ee:05", "ip": "192.168.1.60", "name": "cam"}),
        ("commit",),
        ("reload", "dnsmasq"),
    ]
    assert result["lease"]["macs"] == ["aa:bb:cc:dd:ee:05"]
    assert result["lease"]["ip"] == "192.168.1.60"


async def test_set_updates_the_lease_sharing_a_mac_instead_of_adding(router):
    await call_action(router, "set_static_lease", mac=NAS.upper(), ip="192.168.1.70")

    assert router.log[0] == ("set", "cfg01", {"mac": NAS, "ip": "192.168.1.70"})
    assert not any(entry[0] == "add" for entry in router.log)
    # fields left out keep their stored value
    assert router.committed["cfg01"]["name"] == "nas"
    assert router.committed["cfg01"]["leasetime"] == "12h"


async def test_set_by_id_updates_that_lease_and_can_move_its_mac(router):
    await call_action(
        router,
        "set_static_lease",
        id="cfg02",
        mac="aa:bb:cc:dd:ee:09",
        ip="192.168.1.51",
    )
    assert router.log[0] == (
        "set",
        "cfg02",
        {"mac": "aa:bb:cc:dd:ee:09", "ip": "192.168.1.51"},
    )


async def test_set_writes_dns_and_leasetime_when_given(router):
    await call_action(
        router,
        "set_static_lease",
        mac=TV,
        ip="192.168.1.51",
        dns=True,
        leasetime="infinite",
    )
    assert router.log[0][2] == {
        "mac": TV,
        "ip": "192.168.1.51",
        "dns": "1",
        "leasetime": "infinite",
    }


async def test_a_single_mac_keeps_the_other_macs_of_a_multi_mac_host(router):
    await call_action(router, "set_static_lease", mac=LAPTOP_ETH, ip="192.168.1.53")
    assert router.committed["cfg03"]["mac"] == f"{LAPTOP_WIFI} {LAPTOP_ETH}"
    assert router.committed["cfg03"]["ip"] == "192.168.1.53"


async def test_a_list_of_macs_replaces_the_macs_of_the_host(router):
    await call_action(router, "set_static_lease", mac=[LAPTOP_ETH], ip="192.168.1.52")
    assert router.committed["cfg03"]["mac"] == LAPTOP_ETH


@pytest.mark.parametrize(
    ("data", "key"),
    [
        ({"mac": "nope", "ip": "192.168.1.60"}, "invalid_mac"),
        ({"mac": "aa:bb:cc:dd:ee:05", "ip": "192.168.1.256"}, "invalid_ip"),
        ({"mac": "aa:bb:cc:dd:ee:05", "ip": "fd00::1"}, "invalid_ip"),
        (
            {"mac": "aa:bb:cc:dd:ee:05", "ip": "192.168.1.60", "name": "a_b"},
            "invalid_hostname",
        ),
        (
            {"mac": "aa:bb:cc:dd:ee:05", "ip": "192.168.1.60", "name": "-a"},
            "invalid_hostname",
        ),
        (
            {"mac": "aa:bb:cc:dd:ee:05", "ip": "192.168.1.60", "leasetime": "12 hours"},
            "invalid_leasetime",
        ),
        # the IP of another lease
        ({"mac": "aa:bb:cc:dd:ee:05", "ip": "192.168.1.50"}, "ip_in_use"),
        # a MAC of another lease, next to one that edits a lease
        ({"mac": [NAS, TV], "ip": "192.168.1.60"}, "mac_in_use"),
        ({"id": "cfgnone", "mac": NAS, "ip": "192.168.1.60"}, "lease_not_found"),
        # editing by id into the MAC of another lease
        ({"id": "cfg01", "mac": TV, "ip": "192.168.1.50"}, "mac_in_use"),
    ],
)
async def test_set_rejects_a_user_mistake_before_touching_the_router(router, data, key):
    with pytest.raises(ServiceValidationError) as exc:
        await call_action(router, "set_static_lease", **data)
    assert error_key(exc) == key
    assert router.log == []


async def test_a_lease_may_keep_its_own_ip_and_mac(router):
    await call_action(router, "set_static_lease", mac=NAS, ip="192.168.1.50")
    assert ("commit",) in router.log


async def test_set_reverts_and_does_not_reload_when_a_change_fails(router):
    router.fail_at = "set"
    with pytest.raises(HomeAssistantError) as exc:
        await call_action(router, "set_static_lease", mac=NAS, ip="192.168.1.70")

    assert error_key(exc) == "router_error"
    assert "set exploded" in exc.value.translation_placeholders["error"]
    assert router.log == [("revert",)]


async def test_set_reverts_when_the_commit_fails(router):
    router.fail_at = "commit"
    with pytest.raises(HomeAssistantError):
        await call_action(router, "set_static_lease", mac=NAS, ip="192.168.1.70")
    assert router.log[-1] == ("revert",)
    assert ("reload", "dnsmasq") not in router.log


async def test_set_reports_a_failed_reload_after_the_commit(router):
    router.fail_at = "reload"
    with pytest.raises(HomeAssistantError) as exc:
        await call_action(router, "set_static_lease", mac=NAS, ip="192.168.1.70")
    assert error_key(exc) == "reload_failed"
    assert router.committed["cfg01"]["ip"] == "192.168.1.70"
    assert ("revert",) not in router.log


async def test_set_without_a_response_does_not_read_the_router_back(router):
    assert (
        await call_action(
            router,
            "set_static_lease",
            return_response=False,
            mac=NAS,
            ip="192.168.1.70",
        )
        is None
    )


async def test_add_static_lease_is_a_deprecated_set_that_takes_entry_id(router, caplog):
    hass = SimpleNamespace(data={DOMAIN: {ENTRY: {DATA_CLIENT: router}}})
    call = SimpleNamespace(
        hass=hass,
        data={"entry_id": ENTRY, "mac": NAS, "ip": "192.168.1.70", "name": "nas"},
        return_response=False,
    )
    await services_dhcp._handle_add(call)

    assert router.log[0] == (
        "set",
        "cfg01",
        {"mac": NAS, "ip": "192.168.1.70", "name": "nas"},
    )
    assert "deprecated" in caplog.text


async def test_delete_by_mac_removes_every_lease_sharing_it(router):
    await call_action(router, "delete_static_lease", mac=[NAS, LAPTOP_WIFI])

    assert router.log == [
        ("delete", "cfg01"),
        ("delete", "cfg03"),
        ("commit",),
        ("reload", "dnsmasq"),
    ]
    assert list(router.committed) == ["cfgdns", "lan", "cfg02"]


async def test_delete_by_id_removes_that_lease(router):
    await call_action(router, "delete_static_lease", id="cfg02")
    assert "cfg02" not in router.committed and "cfg01" in router.committed


async def test_delete_of_a_mac_without_a_lease_is_a_no_op(router):
    await call_action(router, "delete_static_lease", mac="aa:bb:cc:dd:ee:99")
    assert router.log == []


async def test_delete_of_an_unknown_id_is_an_error(router):
    with pytest.raises(ServiceValidationError) as exc:
        await call_action(router, "delete_static_lease", id="cfgnone")
    assert error_key(exc) == "lease_not_found"


async def test_delete_reverts_when_a_change_fails(router):
    router.fail_at = "delete"
    with pytest.raises(HomeAssistantError):
        await call_action(router, "delete_static_lease", id="cfg01")
    assert router.log == [("revert",)]
    assert "cfg01" in router.committed


async def test_an_unknown_config_entry_is_a_user_error(router):
    hass = SimpleNamespace(data={DOMAIN: {}})
    call = SimpleNamespace(
        hass=hass, data={"config_entry_id": "nope"}, return_response=True
    )
    with pytest.raises(ServiceValidationError) as exc:
        await services_dhcp._handle_list(call)
    assert error_key(exc) == "entry_not_found"
