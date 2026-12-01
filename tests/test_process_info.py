"""Tests for the process list model."""

from __future__ import annotations

import pytest

from custom_components.openwrt.api.models import ProcessInfo


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        (
            "mosquitto_pub -h 192.0.2.10 -p 1883 -u u -P pa ss -i ap-presence-1 -m home",
            "mosquitto_pub -h 192.0.2.10 -p 1883 -u u -P **REDACTED** -i ap-presence-1 -m home",
        ),
        (
            "mosquitto_sub -u u -P ab -i cd -i ap-presence-check-1 -t t",
            "mosquitto_sub -u u -P **REDACTED** -i ap-presence-check-1 -t t",
        ),
        (
            "{mosquitto_sub} /usr/bin/mosquitto_sub -u u -P secret",
            "{mosquitto_sub} /usr/bin/mosquitto_sub -u u -P **REDACTED**",
        ),
        (
            "/usr/sbin/dropbear -F -P /var/run/dropbear.pid -p 22",
            "/usr/sbin/dropbear -F -P /var/run/dropbear.pid -p 22",
        ),
    ],
)
def test_process_info_hides_mosquitto_password(command: str, expected: str) -> None:
    """Old presence scripts put the MQTT password on mosquitto's command line."""
    assert ProcessInfo(command=command).command == expected
