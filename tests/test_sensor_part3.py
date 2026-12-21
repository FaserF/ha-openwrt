"""Test the OpenWrt sensor platform."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.openwrt.api.base import (
    OpenWrtData,
    SystemResources,
)


async def test_temperature_sensor_returns_after_cleanup() -> None:
    """Test that a sensor removed by the cleanup comes back with a reading."""
    from custom_components.openwrt.sensor import async_setup_entry

    hass = MagicMock()
    entry = MagicMock()
    entry.entry_id = "test_entry"
    entry.data = {}
    entry.options = {}
    coordinator = MagicMock()
    coordinator.data = OpenWrtData(system_resources=SystemResources(temperature=61.4))
    hass.data = {"openwrt": {entry.entry_id: {"coordinator": coordinator}}}
    jobs: list = []
    hass.add_job = jobs.append
    add_entities = MagicMock()
    temp = MagicMock(
        domain="sensor",
        entity_id="sensor.router_temperature",
        unique_id="test_entry_temperature",
    )

    with (
        patch("custom_components.openwrt.sensor.er.async_get"),
        patch(
            "custom_components.openwrt.sensor.er.async_entries_for_config_entry",
            return_value=[temp],
        ),
    ):
        await async_setup_entry(hass, entry, add_entities)
        # The reading drops out before the queued cleanup runs
        coordinator.data.system_resources.temperature = None
        for job in jobs:
            job()

    add_entities.reset_mock()
    coordinator.data.system_resources.temperature = 62.0
    listener = coordinator.async_add_listener.call_args.args[0]
    listener()
    added = [
        e.entity_description.key for c in add_entities.call_args_list for e in c.args[0]
    ]
    assert "temperature" in added


@pytest.mark.parametrize(
    ("family", "interfaces", "last_update_success", "should_remove"),
    [
        ("ipv4", [("lan", "")], True, False),
        ("ipv6", [("lan", "")], True, False),
        ("ipv6", [("wan", "")], True, True),
        ("ipv6", [], True, False),
        ("ipv6", [("wan", "")], False, False),
    ],
)
async def test_network_address_cleanup_preserves_registry_when_address_is_missing(
    family: str,
    interfaces: list[tuple[str, str]],
    last_update_success: bool,
    should_remove: bool,
) -> None:
    """Only prune address entities when a successful snapshot omits the interface."""
    from custom_components.openwrt.api.base import NetworkInterface
    from custom_components.openwrt.sensor import async_setup_entry

    hass = MagicMock()
    entry = MagicMock()
    entry.entry_id = "test_entry"
    entry.data = {}
    entry.options = {}
    coordinator = MagicMock()
    coordinator.data = OpenWrtData(
        network_interfaces=[
            NetworkInterface(name=name, ipv6_address=address)
            for name, address in interfaces
        ]
    )
    coordinator.last_update_success = last_update_success
    coordinator.hass = hass
    hass.data = {"openwrt": {entry.entry_id: {"coordinator": coordinator}}}
    jobs: list = []
    hass.add_job = jobs.append
    entity_registry = MagicMock()
    address_entity = MagicMock(
        domain="sensor",
        entity_id=f"sensor.lan_{family}",
        unique_id=f"test_entry_net_lan_{family}",
    )

    with (
        patch(
            "custom_components.openwrt.sensor.er.async_get",
            return_value=entity_registry,
        ),
        patch(
            "custom_components.openwrt.sensor.er.async_entries_for_config_entry",
            return_value=[address_entity],
        ),
    ):
        await async_setup_entry(hass, entry, MagicMock())
        for job in jobs:
            job()

    assert entity_registry.async_remove.called is should_remove


async def test_ssh_ignores_a_zero_hwmon_reading() -> None:
    """Test that SSH skips a hwmon chip that always reads 0."""
    from custom_components.openwrt.api.ssh import SshClient

    client = SshClient(MagicMock(), MagicMock(), "192.0.2.1", "user", "pass")
    for raw, expected in (("0", None), ("48500", 48.5)):
        client._exec = AsyncMock(side_effect=["", raw])
        resources = SystemResources()
        await client._fetch_dynamic_thermals_ssh(resources)
        assert resources.temperature == expected
        assert bool(resources.temperatures) is (expected is not None)
