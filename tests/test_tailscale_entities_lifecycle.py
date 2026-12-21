"""Tests for Tailscale entity cleanup, diagnostics, and config flow defaults."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.openwrt.api.base import (
    OpenWrtData,
    OpenWrtPackages,
    TailscaleStatus,
)
from custom_components.openwrt.const import (
    CONF_ENABLE_SERVICES,
    CONF_ENABLE_VPN,
    CONF_TRACK_DEVICES,
    DATA_COORDINATOR,
    DOMAIN,
)
from tests.tailscale_test_helpers import (
    ENTRY_ID,
    make_coordinator,
    make_data,
    make_entry,
)


async def _run_binary_cleanup(data: OpenWrtData, registry_entries: list) -> MagicMock:
    from custom_components.openwrt.binary_sensor import async_setup_entry

    entry = make_entry()
    coordinator = make_coordinator(data)
    coordinator.async_add_listener = MagicMock(return_value=MagicMock())
    hass = MagicMock()
    hass.data = {DOMAIN: {ENTRY_ID: {DATA_COORDINATOR: coordinator}}}
    jobs: list = []
    hass.add_job = jobs.append
    ent_reg = MagicMock()

    with (
        patch(
            "custom_components.openwrt.binary_sensor.er.async_get",
            return_value=ent_reg,
        ),
        patch(
            "custom_components.openwrt.binary_sensor.er.async_entries_for_config_entry",
            return_value=registry_entries,
        ),
    ):
        await async_setup_entry(hass, entry, MagicMock())
        for job in jobs:
            await job()
    return ent_reg


def _peer_registry_entries() -> list:
    return [
        MagicMock(
            domain="binary_sensor",
            entity_id="binary_sensor.router_tailscale_peer_peer_a",
            unique_id=f"{ENTRY_ID}_tsvpn_peer_nPeerA_online",
        ),
        MagicMock(
            domain="binary_sensor",
            entity_id="binary_sensor.router_tailscale_peer_gone",
            unique_id=f"{ENTRY_ID}_tsvpn_peer_nGone_online",
        ),
    ]


async def test_setup_cleanup_prunes_stale_peers_when_running() -> None:
    """Registry entries of vanished peers are removed on authoritative data."""
    ent_reg = await _run_binary_cleanup(make_data(), _peer_registry_entries())

    ent_reg.async_remove.assert_called_once_with(
        "binary_sensor.router_tailscale_peer_gone"
    )


@pytest.mark.parametrize(
    "status",
    [
        TailscaleStatus(daemon_running=False, backend_state="daemon_unavailable"),
        TailscaleStatus(daemon_running=True, backend_state="stopped"),
        TailscaleStatus(daemon_running=True, backend_state="needs_login"),
    ],
)
async def test_setup_cleanup_keeps_peers_during_outage(status) -> None:
    """Outages and logged-out states never prune peer entities."""
    ent_reg = await _run_binary_cleanup(make_data(status), _peer_registry_entries())

    ent_reg.async_remove.assert_not_called()


async def test_setup_cleanup_keeps_peers_without_status() -> None:
    """Unknown status (None) never prunes peer entities."""
    data = make_data()
    data.tailscale = None
    ent_reg = await _run_binary_cleanup(data, _peer_registry_entries())

    ent_reg.async_remove.assert_not_called()


async def test_disable_vpn_removes_only_tsvpn_entities(hass) -> None:
    """Disabling VPN removes _tsvpn_ entities but keeps generic tailscale ones."""
    from custom_components.openwrt import _async_cleanup_disabled_features

    entry = make_entry(
        {
            CONF_ENABLE_VPN: False,
            CONF_ENABLE_SERVICES: True,
            CONF_TRACK_DEVICES: True,
        }
    )
    unique_ids = {
        "sensor.router_tailscale_vpn_state": f"{ENTRY_ID}_tsvpn_backend_state",
        "binary_sensor.router_tailscale_peer_a": f"{ENTRY_ID}_tsvpn_peer_nA_online",
        "sensor.router_tailscale_rx": f"{ENTRY_ID}_net_tailscale_rx",
        "binary_sensor.router_service_tailscale": (
            f"{ENTRY_ID}_service_tailscale_running"
        ),
        "switch.router_tailscale": f"{ENTRY_ID}_service_tailscale",
    }
    entries = [
        MagicMock(entity_id=entity_id, domain=entity_id.split(".")[0], unique_id=uid)
        for entity_id, uid in unique_ids.items()
    ]
    ent_reg = MagicMock()

    with (
        patch("custom_components.openwrt.er.async_get", return_value=ent_reg),
        patch("custom_components.openwrt.dr.async_get", return_value=MagicMock()),
        patch(
            "custom_components.openwrt.er.async_entries_for_config_entry",
            return_value=entries,
        ),
        patch(
            "custom_components.openwrt.dr.async_entries_for_config_entry",
            return_value=[],
        ),
    ):
        await _async_cleanup_disabled_features(hass, entry)

    removed = {call.args[0] for call in ent_reg.async_remove.call_args_list}
    assert removed == {
        "sensor.router_tailscale_vpn_state",
        "binary_sensor.router_tailscale_peer_a",
    }


async def test_diagnostics_tailscale_block_is_private() -> None:
    """Diagnostics expose counts/states only."""
    from custom_components.openwrt.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    data = make_data()
    entry = MagicMock()
    entry.data = {}
    entry.options = {}
    entry.entry_id = ENTRY_ID
    entry.unique_id = "router-unique-id"
    hass = MagicMock()
    hass.data = {DOMAIN: {ENTRY_ID: {DATA_COORDINATOR: make_coordinator(data)}}}

    with (
        patch(
            "custom_components.openwrt.diagnostics.async_redact_data",
            side_effect=lambda value, keys: value,
        ),
        patch("homeassistant.helpers.device_registry.async_get"),
        patch("homeassistant.helpers.entity_registry.async_get"),
        patch(
            "homeassistant.helpers.entity_registry.async_entries_for_config_entry",
            return_value=[],
        ),
        patch(
            "homeassistant.helpers.device_registry.async_entries_for_config_entry",
            return_value=[],
        ),
    ):
        diag = await async_get_config_entry_diagnostics(hass, entry)

    assert diag["packages"]["tailscale"] is True
    block = diag["tailscale"]
    assert block == {
        "backend_state": "running",
        "version": "1.98.3-1 (OpenWrt)",
        "daemon_running": True,
        "needs_login": False,
        "peers_total": 2,
        "peers_online": 1,
        "health_count": 0,
        "exit_node_in_use": False,
    }
    text = repr(block) + repr(diag["packages"])
    for private in ("100.64.", "peer-a", "router.example", "example.ts.net"):
        assert private not in text


async def test_config_flow_vpn_default_with_only_tailscale() -> None:
    """The VPN option defaults to on when only Tailscale is installed."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    flow = OpenWrtConfigFlow()
    flow.hass = MagicMock()
    flow._data = {}
    flow._packages = OpenWrtPackages(
        tailscale=True, wireguard=False, openvpn=False, sqm_scripts=False
    )

    with patch(
        "custom_components.openwrt.config_flow.translation.async_get_translations",
        new_callable=AsyncMock,
        return_value={},
    ):
        result = await flow.async_step_packages(None)

    schema = result["data_schema"].schema
    vpn_key = next(key for key in schema if str(key) == CONF_ENABLE_VPN)
    assert vpn_key.default() is True
    assert "**tailscale** | ✅" in str(result["description_placeholders"])


async def test_options_flow_keeps_vpn_enabled_with_only_tailscale() -> None:
    """Re-opening options must not silently turn VPN off on Tailscale-only routers."""
    from custom_components.openwrt.config_flow import OpenWrtOptionsFlow

    flow = OpenWrtOptionsFlow(make_entry({CONF_ENABLE_VPN: True}))
    flow.hass = MagicMock()
    flow._packages = OpenWrtPackages(tailscale=True, wireguard=False, openvpn=False)

    with patch(
        "custom_components.openwrt.config_flow.translation.async_get_translations",
        new_callable=AsyncMock,
        return_value={},
    ):
        result = await flow.async_step_options_packages(None)

    assert result["step_id"] == "options_packages"
    schema = result["data_schema"].schema
    vpn_key = next(key for key in schema if str(key) == CONF_ENABLE_VPN)
    assert vpn_key.default() is True
