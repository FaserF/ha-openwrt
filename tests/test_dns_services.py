"""Tests for the OpenWrt local DNS record actions."""

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
import voluptuous as vol
from homeassistant.core import SupportsResponse
from homeassistant.exceptions import ServiceValidationError

from custom_components.openwrt import services_dns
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
