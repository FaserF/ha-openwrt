"""Tests for the DNS HTTPS record (type 65) wire format codec."""

import pytest

from custom_components.openwrt.helpers.https_rr import (
    HttpsRecord,
    decode_https,
    encode_https,
    normalize_hex,
)

# priority 1, target www.example.com, alpn h2 and h3, ipv4hint 192.0.2.10
REAL = "000103777777076578616d706c6503636f6d000001000602683202683300040004c000020a"
# the same record as on a real router, whose ipv4hint is a private address
ROUTER = "000103777777076578616d706c6503636f6d000001000602683202683300040004c0a8010a"
# priority 1, target ".", ipv6hint 2001:db8::1
IPV6 = "0001" + "00" + "0006" + "0010" + "20010db8000000000000000000000001"


def test_decodes_a_record_into_fields():
    assert decode_https(REAL) == HttpsRecord(
        priority=1,
        target="www.example.com",
        alpn=["h2", "h3"],
        ipv4hint=["192.0.2.10"],
    )


@pytest.mark.parametrize(
    "hexdata",
    [
        REAL,
        ROUTER,
        IPV6,
        "000100",  # the owner name itself, no parameters
        "0000" + "03666f6f076578616d706c6503636f6d00",  # AliasMode to foo.example.com
        "0010" + "03666f6f076578616d706c6503636f6d00" + "0003" + "0002" + "0035",
        "0001" + "00" + "0001" + "0003" + "026832" + "0003" + "0002" + "01bb",
    ],
    ids=["real", "router", "ipv6hint", "bare", "alias", "port", "alpn and port"],
)
def test_a_decoded_record_encodes_back_to_the_same_hex(hexdata):
    record = decode_https(hexdata)
    assert record is not None
    assert encode_https(record) == hexdata


def test_encodes_fields_into_the_real_record():
    record = HttpsRecord(
        target="www.example.com", alpn=["h2", "h3"], ipv4hint=["192.0.2.10"]
    )
    assert encode_https(record) == REAL


def test_hex_may_carry_colons_spaces_and_capitals():
    assert decode_https("00:01:00".upper()) == HttpsRecord()
    assert normalize_hex(" 00:0A 1f ") == "000a1f"


@pytest.mark.parametrize(
    "hexdata",
    [
        "0001" + "00" + "029a" + "0002" + "6869",  # an unknown SvcParam key
        "0001" + "00" + "0000" + "0000",  # the mandatory key
        "00010000030002003500010003026832",  # keys out of order
        "0001" + "00" + "0001" + "0000",  # an empty alpn
        "0001" + "00" + "0003" + "0002" + "0035" + "00",  # trailing bytes
        "0001" + "03777777",  # the name never ends
        "0001" + "c00c",  # a compressed name
        "0001" + "00" + "0004" + "0003" + "c00002",  # an ipv4hint cut short
        "0001" + "03612e62" + "00",  # a label that holds a dot
        "0001" + "40" + "61" * 64 + "00",  # a label of 64 characters
        "00",  # too short
        "zz",  # not hex
        "",
    ],
    ids=[
        "unknown key",
        "mandatory",
        "unordered",
        "empty alpn",
        "trailing",
        "unterminated",
        "compressed",
        "short ipv4",
        "dot in label",
        "long label",
        "short",
        "not hex",
        "empty",
    ],
)
def test_data_that_would_not_round_trip_is_not_an_https_record(hexdata):
    assert decode_https(hexdata) is None


@pytest.mark.parametrize(
    "record",
    [
        HttpsRecord(priority=65536),
        HttpsRecord(priority=-1),
        HttpsRecord(port=65536),
        HttpsRecord(alpn=[""]),
        HttpsRecord(alpn=["a" * 256]),
        HttpsRecord(alpn=["a" * 255] * 300),  # parameters of over 65535 bytes
        HttpsRecord(target="a" * 64 + ".example.com"),
        HttpsRecord(target=".".join(["a" * 60] * 5)),
        HttpsRecord(target="exämple.com"),
        HttpsRecord(ipv4hint=["2001:db8::1"]),
        HttpsRecord(ipv6hint=["192.0.2.1"]),
    ],
    ids=[
        "priority high",
        "priority low",
        "port",
        "empty alpn",
        "long alpn",
        "too many alpn",
        "long label",
        "long name",
        "not ascii",
        "ipv4hint",
        "ipv6hint",
    ],
)
def test_a_record_that_does_not_fit_is_a_value_error_and_nothing_else(record):
    with pytest.raises(ValueError):
        encode_https(record)
