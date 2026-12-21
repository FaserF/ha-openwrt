"""Tests for the OpenWrt local DNS record actions."""

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from custom_components.openwrt import services_dns
from custom_components.openwrt.helpers.https_rr import HttpsRecord, encode_https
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


async def test_set_encodes_an_https_record_from_its_fields(router):
    result = await call_action(
        router,
        "set",
        type="HTTPS",
        name="app.example.com",
        target="www.example.com",
        alpn=["h2", "h3"],
        port=8443,
        ipv4hint=["192.0.2.10"],
        ipv6hint=["2001:db8::10"],
    )

    expected = HttpsRecord(
        target="www.example.com",
        alpn=["h2", "h3"],
        port=8443,
        ipv4hint=["192.0.2.10"],
        ipv6hint=["2001:db8::10"],
    )
    assert router.log[0] == (
        "add",
        {
            "rrname": "app.example.com",
            "rrnumber": "65",
            "hexdata": encode_https(expected),
        },
    )
    assert result["record"]["type"] == "HTTPS"
    assert result["record"]["port"] == 8443


async def test_an_https_record_needs_only_a_name_and_defaults_the_rest(router):
    await call_action(router, "set", type="HTTPS", name="bare.example.com")
    assert router.log[0][1]["hexdata"] == "000100"


async def test_names_may_have_underscore_labels_for_https_on_a_port(router):
    await call_action(
        router, "set", type="HTTPS", name="_8443._https.example.com", port=8443
    )
    assert router.committed["cfgnew1"]["rrname"] == "_8443._https.example.com"


async def test_set_updates_the_record_with_the_same_type_and_name_keeping_its_form(
    router,
):
    await call_action(
        router, "set", type="A", name="nas.EXAMPLE.com", address="192.0.2.99"
    )

    assert router.log[0] == (
        "set",
        "cfgd1",
        {"name": "Nas.example.com.", "ip": "192.0.2.99"},
    )
    assert not any(entry[0] == "add" for entry in router.log)


async def test_a_and_aaaa_of_one_name_are_separate_records(router):
    await call_action(
        router, "set", type="AAAA", name="nas.example.com", address="2001:db8::10"
    )
    assert router.log[0][0] == "add"


async def test_raw_records_of_one_name_are_told_apart_by_their_number(router):
    await call_action(
        router, "set", type="RR", name="raw.example.com", rrnumber=98, hexdata="cc"
    )
    assert router.log[0][0] == "add"

    await call_action(
        router, "set", type="RR", name="raw.example.com", rrnumber=99, hexdata="dd"
    )
    assert router.committed["cfgr2"]["hexdata"] == "dd"


async def test_set_replaces_every_https_field_of_the_record(router):
    await call_action(router, "set", type="HTTPS", name="www.example.com", priority=2)
    assert router.committed["cfgr1"]["hexdata"] == "000200"


async def test_set_updates_the_first_of_several_records_with_the_same_key():
    sections = {
        "cfgd1": {".type": "domain", ".index": 0, "name": "a.example.com", "ip": "192.0.2.1"},
        "cfgd2": {".type": "domain", ".index": 1, "name": "A.example.com", "ip": "192.0.2.2"},
    }  # fmt: skip
    router = FakeRouter(sections)
    await call_action(
        router, "set", type="A", name="a.example.com", address="192.0.2.9"
    )
    assert router.committed["cfgd1"]["ip"] == "192.0.2.9"
    assert router.committed["cfgd2"]["ip"] == "192.0.2.2"


async def test_set_strips_the_fields(router):
    await call_action(
        router, "set", type="A", name=" new.example.com\n", address=" 192.0.2.50 "
    )
    assert router.log[0] == (
        "add",
        {"name": "new.example.com", "ip": "192.0.2.50"},
    )


@pytest.mark.parametrize(
    ("data", "key"),
    [
        ({"type": "A", "name": "-a.example.com", "address": "192.0.2.1"}, "invalid_dns_name"),
        ({"type": "A", "name": "a..example.com", "address": "192.0.2.1"}, "invalid_dns_name"),
        ({"type": "A", "name": "a b.example.com", "address": "192.0.2.1"}, "invalid_dns_name"),
        ({"type": "A", "name": "a\nb.example.com", "address": "192.0.2.1"}, "invalid_dns_name"),
        ({"type": "A", "name": "a" * 64 + ".example.com", "address": "192.0.2.1"}, "invalid_dns_name"),
        ({"type": "A", "name": ".".join(["a" * 60] * 5), "address": "192.0.2.1"}, "invalid_dns_name"),
        ({"type": "A", "name": "a.example.com", "address": "2001:db8::1"}, "invalid_dns_address"),
        ({"type": "AAAA", "name": "a.example.com", "address": "192.0.2.1"}, "invalid_dns_address"),
        ({"type": "AAAA", "name": "a.example.com", "address": "fe80::1%eth0"}, "invalid_dns_address"),
        ({"type": "A", "name": "a.example.com"}, "missing_field"),
        ({"type": "CNAME", "name": "a.example.com"}, "missing_field"),
        ({"type": "CNAME", "name": "a.example.com", "target": "."}, "invalid_dns_name"),
        ({"type": "HTTPS", "name": "a.example.com", "target": "bad name"}, "invalid_dns_name"),
        ({"type": "HTTPS", "name": "a.example.com", "priority": 65536}, "out_of_range"),
        ({"type": "HTTPS", "name": "a.example.com", "priority": -1}, "out_of_range"),
        ({"type": "HTTPS", "name": "a.example.com", "port": 0}, "out_of_range"),
        ({"type": "HTTPS", "name": "a.example.com", "alpn": ["h 2"]}, "invalid_alpn"),
        ({"type": "HTTPS", "name": "a.example.com", "alpn": [""]}, "invalid_alpn"),
        ({"type": "HTTPS", "name": "a.example.com", "alpn": ["h2,h3"]}, "invalid_alpn"),
        ({"type": "HTTPS", "name": "a.example.com", "alpn": ["a" * 256]}, "invalid_alpn"),
        ({"type": "HTTPS", "name": "a.example.com", "ipv4hint": ["2001:db8::1"]}, "invalid_dns_address"),
        ({"type": "HTTPS", "name": "a.example.com", "ipv6hint": ["192.0.2.1"]}, "invalid_dns_address"),
        ({"type": "RR", "name": "a.example.com", "hexdata": "aa"}, "missing_field"),
        ({"type": "RR", "name": "a.example.com", "rrnumber": 0, "hexdata": "aa"}, "out_of_range"),
        ({"type": "RR", "name": "a.example.com", "rrnumber": 65536, "hexdata": "aa"}, "out_of_range"),
        ({"type": "RR", "name": "a.example.com", "rrnumber": 16, "hexdata": "aa"}, "reserved_rrnumber"),
        ({"type": "RR", "name": "a.example.com", "rrnumber": 99, "hexdata": "abc"}, "invalid_hexdata"),
        ({"type": "RR", "name": "a.example.com", "rrnumber": 99, "hexdata": "zz"}, "invalid_hexdata"),
        # the line of the record in the dnsmasq config would be over 1000 characters
        ({"type": "RR", "name": "a.example.com", "rrnumber": 99, "hexdata": "ab" * 488}, "record_too_long"),
        ({"type": "HTTPS", "name": "a.example.com", "ipv6hint": ["2001:db8::1"] * 40}, "record_too_long"),
        # and a value too large for the record itself
        ({"type": "HTTPS", "name": "a.example.com", "alpn": ["a" * 255] * 300}, "record_too_long"),
        # the data of an HTTPS record belong in an HTTPS record
        ({"type": "RR", "name": "a.example.com", "rrnumber": 65, "hexdata": WWW_HEX}, "rr_is_https"),
        # only the router knows the rest: the other records, whatever their source
        ({"type": "CNAME", "name": "host.example.com", "target": "nas.example.com"}, "cname_conflict"),
        ({"type": "CNAME", "name": "ADS.example.com", "target": "nas.example.com"}, "cname_conflict"),
        ({"type": "A", "name": "ads.example.com", "address": "192.0.2.5"}, "dns_record_not_editable"),
        ({"type": "A", "name": "a.example.com", "address": "192.0.2.5"}, "dns_record_not_editable"),
        ({"type": "CNAME", "name": "nas.example.com", "target": "web.example.com"}, "cname_conflict"),
        ({"type": "A", "name": "FILES.example.com.", "address": "192.0.2.1"}, "cname_conflict"),
        ({"type": "CNAME", "name": "me.example.com", "target": "me.example.com."}, "cname_loop"),
        ({"type": "CNAME", "name": "new.example.com", "target": "new.example.com"}, "cname_loop"),
        ({"type": "CNAME", "name": "files.example.com", "target": "web.example.com"}, "cname_loop"),
        # alias mode: a target and nothing else
        ({"type": "HTTPS", "name": "a.example.com", "priority": 0}, "alias_needs_target"),
        ({"type": "HTTPS", "name": "a.example.com", "priority": 0, "target": "."}, "alias_needs_target"),
        ({"type": "HTTPS", "name": "a.example.com", "priority": 0, "target": "b.example.com", "alpn": ["h2"]}, "alias_has_parameters"),
        ({"type": "HTTPS", "name": "a.example.com", "priority": 0, "target": "b.example.com", "port": 8443}, "alias_has_parameters"),
        ({"type": "HTTPS", "name": "a.example.com", "priority": 0, "target": "b.example.com", "ipv4hint": ["192.0.2.1"]}, "alias_has_parameters"),
        ({"type": "HTTPS", "name": "a.example.com", "priority": 0, "target": "b.example.com", "ipv6hint": ["2001:db8::1"]}, "alias_has_parameters"),
    ],
)  # fmt: skip
async def test_set_rejects_a_mistake_before_touching_the_router(router, data, key):
    with pytest.raises(ServiceValidationError) as exc:
        await call_action(router, "set", **data)
    assert error_key(exc) == key
    assert router.log == []


async def test_a_raw_record_may_have_no_data(router):
    await call_action(router, "set", type="RR", name="new.example.com", rrnumber=99)
    # an empty value is no option, so none is written
    assert router.log[0] == ("add", {"rrname": "new.example.com", "rrnumber": "99"})

    await call_action(router, "set", type="RR", name="raw.example.com", rrnumber=99)
    assert router.committed["cfgr2"]["hexdata"] == ""


async def test_an_alias_is_a_priority_0_with_a_target_and_nothing_else(router):
    await call_action(
        router,
        "set",
        type="HTTPS",
        name="new.example.com",
        priority=0,
        target="foo.example.com",
    )
    assert router.log[0][1]["hexdata"] == ALIAS_HEX


async def test_a_record_line_of_exactly_1000_characters_is_accepted(router):
    # --dns-rr=a.example.com,99, takes 26 characters, so 974 are left for the data
    await call_action(
        router,
        "set",
        type="RR",
        name="a.example.com",
        rrnumber=99,
        hexdata="ab" * 487,
    )
    assert ("commit",) in router.log


@pytest.mark.parametrize(
    "data",
    [
        {"type": "HTTPS", "alpn": ["h2"], "ipv4hint": ["192.0.2.10"]},
        {"type": "RR", "rrnumber": 65, "hexdata": ODD_HEX},
        {"type": "RR", "rrnumber": 99, "hexdata": "aabb"},
    ],
    ids=["HTTPS", "RR 65", "RR"],
)
async def test_the_same_set_again_and_again_keeps_one_section(router, data):
    for _ in range(3):
        await call_action(router, "set", name="new.example.com", **data)

    created = [
        v for v in router.committed.values() if v.get("rrname") == "new.example.com"
    ]
    assert len(created) == 1
    assert [e[0] for e in router.log].count("commit") == 1


async def test_set_and_delete_refuse_when_a_name_is_also_one_that_cannot_be_edited():
    sections = {
        "cfgd": {".type": "domain", ".index": 0, "name": "dup.example.com", "ip": "192.0.2.1"},
        "cfgh": {".type": "hostrecord", ".index": 1, "name": "dup.example.com", "ip": "192.0.2.2"},
    }  # fmt: skip
    router = FakeRouter(sections)
    for action, extra in (("set", {"address": "192.0.2.9"}), ("delete", {})):
        with pytest.raises(ServiceValidationError) as exc:
            await call_action(router, action, type="A", name="dup.example.com", **extra)
        assert error_key(exc) == "dns_record_not_editable"
    assert router.log == []
    assert "cfgd" in router.committed


async def test_a_cname_may_point_at_a_chain_that_does_not_come_back(router):
    await call_action(
        router, "set", type="CNAME", name="blog.example.com", target="web.example.com"
    )
    assert router.committed["cfgnew1"]["target"] == "web.example.com"


async def test_a_cname_may_move_to_a_new_target(router):
    await call_action(
        router, "set", type="CNAME", name="web.example.com", target="nas.example.com"
    )
    assert router.committed["cfgc2"]["target"] == "nas.example.com"


async def test_set_reverts_and_does_not_reload_when_a_change_fails(router):
    router.fail_at = "add"
    with pytest.raises(HomeAssistantError) as exc:
        await call_action(
            router, "set", type="A", name="new.example.com", address="192.0.2.50"
        )
    assert error_key(exc) == "router_error"
    assert router.log == [("revert",)]
