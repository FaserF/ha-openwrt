"""Tests for the OpenWrt local DNS record actions."""

import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from custom_components.openwrt import services_dns
from tests.test_dhcp_services import CV as CV_DHCP
from tests.test_dhcp_services import ENTRY, FakeRouter, make_hass

# www.example.com, priority 1, alpn h2 and h3, ipv4hint 192.0.2.10
WWW_HEX = "000103777777076578616d706c6503636f6d000001000602683202683300040004c000020a"
# priority 0, target foo.example.com
ALIAS_HEX = "0000" + "03666f6f076578616d706c6503636f6d00"
# a record with an SvcParam this integration cannot represent
ODD_HEX = "000100029a00026869"

SECTIONS: dict[str, dict[str, Any]] = {
    "cfgdns": {
        ".type": "dnsmasq",
        ".index": 0,
        "address": ["/ads.example.com/192.0.2.99", "/block.example.com/"],
    },
    "cfgd1": {
        ".type": "domain",
        ".index": 1,
        "name": "Nas.example.com.",
        "ip": "192.0.2.10",
    },
    "cfgd2": {
        ".type": "domain",
        ".index": 2,
        "name": "v6.example.com",
        "ip": "2001:db8::10",
    },
    "cfgd3": {
        ".type": "domain",
        ".index": 3,
        "name": ["a.example.com", "b.example.com"],
        "ip": "192.0.2.11",
    },
    "cfgc1": {
        ".type": "cname",
        ".index": 4,
        "cname": "files.example.com",
        "target": "nas.example.com",
    },
    "cfgc2": {
        ".type": "cname",
        ".index": 5,
        "cname": "web.example.com",
        "target": "files.example.com",
    },
    "cfgr1": {
        ".type": "dnsrr",
        ".index": 6,
        "rrname": "www.example.com",
        "rrnumber": "65",
        "hexdata": WWW_HEX,
    },
    "cfgr2": {
        ".type": "dnsrr",
        ".index": 7,
        "rrname": "raw.example.com",
        "rrnumber": "99",
        "hexdata": "AA:BB",
    },
    "cfgr3": {
        ".type": "dnsrr",
        ".index": 8,
        "rrname": "odd.example.com",
        "rrnumber": "65",
        "hexdata": ODD_HEX,
    },
    "cfgh1": {
        ".type": "hostrecord",
        ".index": 9,
        "name": "host.example.com",
        "ip": ["192.0.2.20", "2001:db8::20"],
    },
    # no data at all, which dnsmasq and LuCI accept
    "cfgr5": {
        ".type": "dnsrr",
        ".index": 10,
        "rrname": "empty.example.com",
        "rrnumber": "99",
    },
    # alias mode: priority 0 and a target name
    "cfgr6": {
        ".type": "dnsrr",
        ".index": 11,
        "rrname": "alias.example.com",
        "rrnumber": "65",
        "hexdata": ALIAS_HEX,
    },
    # priority 0 and a dot: the service is not available, which is no HTTPS service
    "cfgr7": {
        ".type": "dnsrr",
        ".index": 12,
        "rrname": "gone.example.com",
        "rrnumber": "65",
        "hexdata": "000000",
    },
}
ALIAS = {
    "priority": 0,
    "target": "foo.example.com",
    "alpn": [],
    "port": None,
    "ipv4hint": [],
    "ipv6hint": [],
}
WWW = {
    "priority": 1,
    "target": "www.example.com",
    "alpn": ["h2", "h3"],
    "port": None,
    "ipv4hint": ["192.0.2.10"],
    "ipv6hint": [],
}


@pytest.fixture
@pytest.fixture
def router() -> FakeRouter:
    return FakeRouter(SECTIONS)


def call_action(router: FakeRouter, action: str, return_response=True, **data):
    """Run an action handler as Home Assistant would, after schema validation."""
    handler = {
        "list": services_dns._handle_list,
        "set": services_dns._handle_set,
        "delete": services_dns._handle_delete,
    }[action]
    call = SimpleNamespace(
        hass=make_hass(router),
        data={"config_entry_id": ENTRY, **data},
        return_response=return_response,
    )
    return handler(call)


def error_key(exc: pytest.ExceptionInfo) -> str:
    return exc.value.translation_key


# the validators of conftest's mocked config_validation validate nothing: use strict ones
CV = CV_DHCP


def register() -> dict[str, Any]:
    """Register the actions and return each one's schema."""
    registered = {}
    with (
        patch.object(services_dns, "cv", CV),
        patch.object(
            services_dns,
            "async_register_admin_service",
            lambda hass, domain, name, handler, schema, supports_response: (
                registered.update({name: schema})
            ),
        ),
    ):
        services_dns.register_dns_services(MagicMock())
    return registered


@pytest.mark.parametrize(
    ("action", "data"),
    [
        ("set", {"type": "A", "name": "new.example.com", "address": "192.0.2.50"}),
        ("delete", {"type": "RR", "name": "raw.example.com", "rrnumber": 99}),
    ],
)
async def test_dns_changes_reload_dnsmasq_even_when_odhcpd_serves_dhcp(action, data):
    """odhcpd as the main DHCP server only turns off dnsmasq's DHCP, not its DNS."""
    router = FakeRouter({**SECTIONS, "cfgodhcpd": {".type": "odhcpd", "maindhcp": "1"}})
    await call_action(router, action, **data)
    assert [e for e in router.log if e[0] == "reload"] == [("reload", "dnsmasq")]


NEW_RECORD = {"type": "A", "name": "new.example.com", "address": "192.0.2.50"}


@pytest.mark.parametrize(
    ("action", "data"),
    [
        ("set", NEW_RECORD),  # changes nothing
        ("delete", {"type": "A", "name": "none.example.com"}),  # finds nothing
    ],
    ids=["no-op set", "delete of nothing"],
)
async def test_a_failed_reload_keeps_the_change_and_the_next_write_retries_it(
    router, action, data
):
    router.reload_fails = {"dnsmasq"}
    with pytest.raises(HomeAssistantError) as exc:
        await call_action(router, "set", **NEW_RECORD)
    assert error_key(exc) == "reload_failed"
    assert "cfgnew1" in router.committed
    assert router.log[-1] == ("commit",)  # no other server tried, no revert
    router.log.clear()

    router.reload_fails = set()
    await call_action(router, action, **data)
    assert router.log == [("reload", "dnsmasq")]

    # reloaded: the next no-op has nothing left to do
    router.log.clear()
    await call_action(router, action, **data)
    assert router.log == []


async def test_set_answers_with_the_record_it_saved_without_reading_the_router(router):
    router.fail_after_commit = True  # a read after the commit would fail
    result = await call_action(
        router, "set", type="A", name="new.example.com", address="192.0.2.50"
    )
    assert "cfgnew1" in router.committed
    assert result["record"]["address"] == "192.0.2.50"


@pytest.mark.parametrize(
    "data",
    [
        {"type": "A", "name": "NAS.example.com", "address": "192.0.2.10"},
        {
            "type": "HTTPS",
            "name": "www.example.com",
            "target": "www.example.com",
            "alpn": ["h2", "h3"],
            "ipv4hint": ["192.0.2.10"],
        },
    ],
    ids=["A", "HTTPS"],
)
async def test_a_set_that_changes_nothing_saves_and_reloads_nothing(router, data):
    result = await call_action(router, "set", **data)

    assert router.log == []
    assert result["record"]["name"] in {"Nas.example.com.", "www.example.com"}


async def test_concurrent_sets_of_one_record_write_it_once(router):
    """The second action reads after the first committed, so it updates the record."""
    await asyncio.gather(
        call_action(
            router, "set", type="A", name="new.example.com", address="192.0.2.50"
        ),
        call_action(
            router, "set", type="A", name="NEW.example.com.", address="192.0.2.51"
        ),
    )

    sections = [
        v
        for v in router.committed.values()
        if any(value == "new.example.com" for value in v.values())
    ]
    assert len(sections) == 1 and sections[0]["ip"] == "192.0.2.51"
    assert [e[0] for e in router.log if e[0] in ("add", "set")] == ["add", "set"]


async def test_set_refuses_to_publish_somebody_elses_staged_changes(router):
    router.staged["cfgluci"] = {
        ".type": "domain",
        "name": "x.example.com",
        "ip": "192.0.2.9",
    }
    with pytest.raises(ServiceValidationError) as exc:
        await call_action(
            router, "set", type="A", name="new.example.com", address="192.0.2.50"
        )

    assert error_key(exc) == "staged_changes"
    # no write, and no revert that would throw the other edit away
    assert router.log == []
    assert "cfgluci" in router.staged


async def test_cancelling_a_set_reverts_the_staged_change(router):
    router.block_at = "set"
    task = asyncio.create_task(
        call_action(
            router, "set", type="A", name="nas.example.com", address="192.0.2.99"
        )
    )
    await router.blocked.wait()
    assert router.staged != router.committed

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert router.staged == router.committed
    assert router.log[-1] == ("revert",)
    assert ("commit",) not in router.log


async def test_set_without_a_response_does_not_read_the_router_back(router):
    assert (
        await call_action(
            router,
            "set",
            return_response=False,
            type="A",
            name="new.example.com",
            address="192.0.2.50",
        )
        is None
    )


async def test_delete_removes_the_section_then_commits_and_reloads(router):
    await call_action(router, "delete", type="RR", name="raw.example.com", rrnumber=99)

    assert router.log == [("delete", "cfgr2"), ("commit",), ("reload", "dnsmasq")]
    assert "cfgr2" not in router.committed


async def test_delete_matches_the_name_in_any_case_with_or_without_the_dot(router):
    await call_action(router, "delete", type="A", name=" NAS.example.com ")
    assert "cfgd1" not in router.committed


async def test_delete_removes_every_record_with_the_key():
    sections = {
        "cfgc1": {".type": "cname", ".index": 0, "cname": "a.example.com", "target": "x.example.com"},
        "cfgc2": {".type": "cname", ".index": 1, "cname": "a.example.com", "target": "y.example.com"},
        "cfgc3": {".type": "cname", ".index": 2, "cname": "b.example.com", "target": "y.example.com"},
    }  # fmt: skip
    router = FakeRouter(sections)
    await call_action(router, "delete", type="CNAME", name="a.example.com")
    assert list(router.committed) == ["cfgc3"]


@pytest.mark.parametrize(
    "data",
    [
        {"type": "A", "name": "none.example.com"},
        # the type tells records of one name apart, and so does the number of a raw RR
        {"type": "AAAA", "name": "nas.example.com"},
        {"type": "RR", "name": "raw.example.com", "rrnumber": 98},
    ],
    ids=["unknown name", "other type", "other number"],
)
async def test_delete_of_a_record_that_does_not_exist_is_a_no_op(router, data):
    assert await call_action(router, "delete", **data) is None
    assert router.log == []


@pytest.mark.parametrize(
    ("data", "key"),
    [
        ({"type": "RR", "name": "raw.example.com"}, "missing_field"),
        ({"type": "A", "name": "a.example.com"}, "dns_record_not_editable"),
        ({"type": "A", "name": "host.example.com"}, "dns_record_not_editable"),
        ({"type": "A", "name": "ads.example.com"}, "dns_record_not_editable"),
    ],
)  # fmt: skip
async def test_delete_refuses_what_it_cannot_remove(router, data, key):
    with pytest.raises(ServiceValidationError) as exc:
        await call_action(router, "delete", **data)
    assert error_key(exc) == key
    assert router.log == []


async def test_delete_refuses_while_somebody_has_staged_changes(router):
    router.staged["cfgluci"] = {".type": "domain"}
    with pytest.raises(ServiceValidationError) as exc:
        await call_action(router, "delete", type="A", name="nas.example.com")
    assert error_key(exc) == "staged_changes"
    assert router.log == []


async def test_delete_reverts_when_the_change_fails(router):
    router.fail_at = "delete"
    with pytest.raises(HomeAssistantError):
        await call_action(
            router, "delete", type="RR", name="raw.example.com", rrnumber=99
        )
    assert router.log == [("revert",)]
    assert "cfgr2" in router.committed
