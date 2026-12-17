"""Tests for the OpenWrt local DNS record actions."""

import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
import voluptuous as vol
from homeassistant.core import SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from custom_components.openwrt import services_dns
from custom_components.openwrt.helpers.https_rr import HttpsRecord, encode_https
from custom_components.openwrt.services import register_services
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


def test_actions_are_registered_for_admins_with_their_response_support():
    registered = {}
    with patch.object(
        services_dns,
        "async_register_admin_service",
        lambda hass, domain, name, handler, schema, supports_response: (
            registered.update({name: supports_response})
        ),
    ):
        services_dns.register_dns_services(MagicMock())
    assert registered == {
        "list_dns_records": SupportsResponse.ONLY,
        "set_dns_record": SupportsResponse.OPTIONAL,
        "delete_dns_record": SupportsResponse.NONE,
    }


def test_register_services_registers_the_dns_actions(hass):
    with patch("custom_components.openwrt.services.register_dns_services") as dns:
        register_services(hass)
    dns.assert_called_once_with(hass)


def _ensure_list(value):
    return [] if value is None else value if isinstance(value, list) else [value]


# the validators of conftest's mocked config_validation validate nothing: use strict ones
CV = SimpleNamespace(**vars(CV_DHCP), ensure_list=_ensure_list)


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


LISTED_HTTPS = {
    "source": "section",
    "editable": True,
    "type": "HTTPS",
    "name": "www.example.com",
    "priority": 1,
    "target": ".",
    "alpn": ["h2", "h3"],
    "port": None,
    "ipv4hint": ["192.0.2.10"],
    "ipv6hint": [],
}


def test_set_takes_back_a_record_as_listed_and_types_what_it_is_given():
    schema = register()["set_dns_record"]
    assert schema({"config_entry_id": ENTRY, **LISTED_HTTPS})["port"] is None

    data = schema(
        {
            "config_entry_id": ENTRY,
            "type": "https",
            "name": "www.example.com",
            "priority": 2.0,
            "port": 443.0,
            "alpn": "h2",
            "rrnumber": 65.0,
        }
    )
    assert (data["type"], data["priority"], data["port"], data["alpn"]) == (
        "HTTPS",
        2,
        443,
        ["h2"],
    )
    assert data["rrnumber"] == 65


@pytest.mark.parametrize("action", ["set_dns_record", "delete_dns_record"])
@pytest.mark.parametrize(
    "bad",
    [
        {"id": "cfg0e2a1b"},  # the id of an anonymous section moves with the file
        {"type": "TXT"},
        {"name": 5},
        {"rrnumber": "abc"},
    ],
    ids=["id", "type", "name", "rrnumber"],
)
def test_the_schemas_refuse_what_the_actions_do_not_take(action, bad):
    schema = register()[action]
    data = {"config_entry_id": ENTRY, "type": "A", "name": "nas.example.com"}
    schema(data)
    with pytest.raises(vol.Invalid):
        schema({**data, **bad})


@pytest.mark.parametrize(
    "bad", [{"alpn": [1]}, {"port": "abc"}, {"priority": "x"}, {"address": 5}]
)
def test_set_refuses_values_of_the_wrong_type(bad):
    with pytest.raises(vol.Invalid):
        register()["set_dns_record"](
            {"config_entry_id": ENTRY, "type": "HTTPS", "name": "a.example.com", **bad}
        )


async def test_list_describes_every_kind_of_record(router):
    records = (await call_action(router, "list"))["records"]

    def entry(rtype, name, **fields):
        source = fields.pop("source", "section")
        editable = fields.pop("editable", source == "section")
        return {
            "source": source,
            "editable": editable,
            "type": rtype,
            "name": name,
            **fields,
        }

    assert records == [
        # the address list option of the dnsmasq section: read-only. An address that
        # makes a name unreachable is not an A record, so it is not listed
        entry(
            "A",
            "ads.example.com",
            source="list_option",
            editable=False,
            address="192.0.2.99",
        ),
        # the stored form of a name is kept
        entry("A", "Nas.example.com.", address="192.0.2.10"),
        entry("AAAA", "v6.example.com", address="2001:db8::10"),
        # one record for each name of a section with several, none of them editable
        entry("A", "a.example.com", address="192.0.2.11", editable=False),
        entry("A", "b.example.com", address="192.0.2.11", editable=False),
        entry("CNAME", "files.example.com", target="nas.example.com"),
        entry("CNAME", "web.example.com", target="files.example.com"),
        entry("HTTPS", "www.example.com", **WWW),
        entry("RR", "raw.example.com", rrnumber=99, hexdata="aabb"),
        # an HTTPS record with a parameter that cannot be edited stays whole as a raw RR
        entry("RR", "odd.example.com", rrnumber=65, hexdata=ODD_HEX),
        # a hostrecord section: one record for each name and address, read-only
        entry("A", "host.example.com", address="192.0.2.20", editable=False),
        entry("AAAA", "host.example.com", address="2001:db8::20", editable=False),
        # no data is fine
        entry("RR", "empty.example.com", rrnumber=99, hexdata=""),
        entry("HTTPS", "alias.example.com", **ALIAS),
        # an alias to nowhere is not a service either
        entry("RR", "gone.example.com", rrnumber=65, hexdata="000000"),
    ]


async def test_list_shows_a_dnsrr_without_a_numeric_type_as_a_read_only_raw_record():
    sections = {
        "cfgr": {
            ".type": "dnsrr",
            ".index": 0,
            "rrname": "bad.example.com",
            "rrnumber": "abc",
            "hexdata": "AA",
        }
    }
    records = (await call_action(FakeRouter(sections), "list"))["records"]
    assert records == [
        {
            "source": "section",
            "editable": False,
            "type": "RR",
            "name": "bad.example.com",
            "rrnumber": "abc",
            "hexdata": "aa",
        }
    ]


async def test_list_reads_an_address_option_that_is_a_string_and_not_a_list():
    sections = {
        "cfgdns": {".type": "dnsmasq", "address": "/ads.example.com/192.0.2.99"},
    }
    records = (await call_action(FakeRouter(sections), "list"))["records"]
    assert [(r["name"], r["address"], r["source"]) for r in records] == [
        ("ads.example.com", "192.0.2.99", "list_option")
    ]


@pytest.mark.parametrize(
    "hexdata",
    [
        "0001" + "40" + ("a" * 64).encode().hex() + "00",  # a label of 64 characters
        "0001" + "00" + "0001" + "0006" + "05" + b"h2,h3".hex(),  # one ID with a comma
    ],
    ids=["long label", "comma in alpn"],
)
async def test_list_shows_an_https_record_the_editor_would_refuse_as_a_raw_one(hexdata):
    sections = {
        "cfgr": {
            ".type": "dnsrr",
            ".index": 0,
            "rrname": "odd.example.com",
            "rrnumber": "65",
            "hexdata": hexdata,
        }
    }
    record = (await call_action(FakeRouter(sections), "list"))["records"][0]
    assert (record["type"], record["editable"]) == ("RR", True)


async def test_every_listed_record_can_be_fed_back_to_set(router):
    """What list returns is what set takes: a record is not touched, or refused."""
    records = (await call_action(router, "list"))["records"]
    for record in records:
        if record["editable"]:
            await call_action(router, "set", **record)
        else:
            with pytest.raises(ServiceValidationError) as exc:
                await call_action(router, "set", **record)
            assert error_key(exc) == "dns_record_not_editable"
    assert router.log == []


async def test_list_of_a_router_without_records_is_empty():
    assert await call_action(FakeRouter({}), "list") == {"records": []}


async def test_set_adds_a_domain_section_for_an_a_record_then_commits_and_reloads(
    router,
):
    result = await call_action(
        router, "set", type="A", name="new.example.com", address="192.0.2.50"
    )

    assert router.log == [
        ("add", {"name": "new.example.com", "ip": "192.0.2.50"}),
        ("commit",),
        ("reload", "dnsmasq"),
    ]
    assert router.committed["cfgnew1"][".type"] == "domain"
    assert result["record"]["address"] == "192.0.2.50"
    assert "id" not in result["record"]


@pytest.mark.parametrize(
    ("data", "section", "values"),
    [
        (
            {"type": "AAAA", "address": "2001:db8::50"},
            "domain",
            {"name": "new.example.com", "ip": "2001:db8::50"},
        ),
        (
            {"type": "CNAME", "target": "nas.example.com"},
            "cname",
            {"cname": "new.example.com", "target": "nas.example.com"},
        ),
        (
            {"type": "RR", "rrnumber": 99, "hexdata": "AA:bb cc"},
            "dnsrr",
            {"rrname": "new.example.com", "rrnumber": "99", "hexdata": "aabbcc"},
        ),
    ],
    ids=["AAAA", "CNAME", "RR"],
)
async def test_set_maps_each_type_to_its_uci_section(router, data, section, values):
    await call_action(router, "set", name="new.example.com", **data)
    assert router.log[0] == ("add", values)
    assert router.committed["cfgnew1"][".type"] == section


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

    sections = [v for v in router.committed.values() if "new.example.com" in v.values()]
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
