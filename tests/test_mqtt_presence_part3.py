"""Test the OpenWrt MQTT presence detection integration."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from custom_components.openwrt.const import (
    CONF_MQTT_BROKER,
    CONF_MQTT_PASSWORD,
    CONF_MQTT_PORT,
    CONF_MQTT_PRESENCE,
    CONF_MQTT_USERNAME,
    CONF_MQTT_ZONE,
    DOMAIN,
)


@pytest.fixture
@pytest.fixture
def mock_config_entry():
    """Mock config entry."""
    entry = MagicMock()
    entry.entry_id = "test_entry"
    entry.unique_id = "11:22:33:44:55:66"
    entry.data = {
        CONF_HOST: "192.168.1.1",
        CONF_USERNAME: "root",
        CONF_PASSWORD: "password",
    }
    entry.options = {}
    entry.add_to_hass = MagicMock()
    return entry


async def test_mqtt_discovery_cleanup_allowed_characters(hass: HomeAssistant) -> None:
    """Test that MQTT discovery cleanup topics only contain allowed characters."""
    import re

    from custom_components.openwrt.coordinator import OpenWrtDataCoordinator

    config_entry = MagicMock()
    config_entry.options = {}
    config_entry.data = {
        "host": "openwrt.local",
        "username": "root",
        "password": "password",
    }
    config_entry.entry_id = "test_entry"

    mock_client = AsyncMock()

    with patch("custom_components.openwrt.coordinator.storage.Store") as mock_store:
        mock_store.return_value.async_load = AsyncMock(return_value={})
        coordinator = OpenWrtDataCoordinator(hass, config_entry, mock_client)

    # Set router_id with dots and other characters
    coordinator.router_id = "openwrt.local"

    # Mock the hass services async_call
    calls = []

    async def mock_async_call(domain, service, service_data, **kwargs):
        if domain == "mqtt" and service == "publish":
            calls.append(service_data)

    hass.services.async_call = mock_async_call
    hass.services.has_service = MagicMock(return_value=True)

    # Call cleanup
    await coordinator._async_discovery_mqtt_device_cleanup("AA:BB:CC:DD:EE:FF")

    # Verify calls
    assert len(calls) > 0
    for call in calls:
        topic = call["topic"]
        if "device_tracker" in topic:
            parts = topic.split("/")
            node_id = parts[2]
            assert re.match(r"^[a-zA-Z0-9_-]+$", node_id), (
                f"Node ID '{node_id}' in topic '{topic}' contains illegal characters"
            )


async def test_mqtt_discovery_cleanup_active_topic_and_ownership(
    hass: HomeAssistant,
) -> None:
    """Test that MQTT cleanup clears the active discovery topic and preserves status if another entry tracks the MAC."""
    from custom_components.openwrt.const import CONF_TRACKED_DEVICES, DATA_COORDINATOR
    from custom_components.openwrt.coordinator import OpenWrtDataCoordinator

    # Entry 1
    config_entry1 = MagicMock()
    config_entry1.options = {CONF_MQTT_PRESENCE: True}
    config_entry1.data = {"host": "192.168.1.1"}
    config_entry1.entry_id = "entry_1"
    config_entry1.unique_id = "11:22:33:44:55:66"

    # Entry 2 (also tracks the same device)
    config_entry2 = MagicMock()
    config_entry2.options = {
        CONF_MQTT_PRESENCE: True,
        CONF_TRACKED_DEVICES: ["aa:bb:cc:dd:ee:01"],
    }
    config_entry2.data = {"host": "192.168.1.2"}
    config_entry2.entry_id = "entry_2"
    config_entry2.unique_id = "11:22:33:44:55:77"

    mock_client1 = AsyncMock()
    mock_client2 = AsyncMock()

    with patch("custom_components.openwrt.coordinator.storage.Store") as mock_store:
        mock_store.return_value.async_load = AsyncMock(return_value={})
        coord1 = OpenWrtDataCoordinator(hass, config_entry1, mock_client1)
        coord2 = OpenWrtDataCoordinator(hass, config_entry2, mock_client2)

    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN]["entry_1"] = {DATA_COORDINATOR: coord1}
    hass.data[DOMAIN]["entry_2"] = {DATA_COORDINATOR: coord2}

    published_topics = []

    async def mock_publish(domain, service, service_data, **kwargs):
        if domain == "mqtt" and service == "publish":
            published_topics.append(service_data["topic"])

    hass.services.async_call = mock_publish
    hass.services.has_service = MagicMock(return_value=True)

    # Cleanup on coord1 while coord2 still tracks aa:bb:cc:dd:ee:01
    await coord1._async_discovery_mqtt_device_cleanup("aa:bb:cc:dd:ee:01")

    # Active topic must be cleared
    assert (
        "homeassistant/device_tracker/openwrt_mqtt_aa_bb_cc_dd_ee_01/config"
        in published_topics
    )
    # Status topic must NOT be cleared because entry_2 still tracks it
    assert "presence/aa_bb_cc_dd_ee_01" not in published_topics

    # Now remove aa:bb:cc:dd:ee:01 from entry_2 whitelist
    config_entry2.options[CONF_TRACKED_DEVICES] = ["00:11:22:33:44:55"]
    published_topics.clear()

    # Cleanup again on coord1 - now status topic SHOULD be cleared
    await coord1._async_discovery_mqtt_device_cleanup("aa:bb:cc:dd:ee:01")
    assert "presence/aa_bb_cc_dd_ee_01" in published_topics


async def test_mqtt_cleanup_skipped_when_never_enabled(hass: HomeAssistant) -> None:
    """Test that cleanup loop is NOT scheduled on startup when MQTT presence was never enabled."""
    from custom_components.openwrt.api.base import OpenWrtData
    from custom_components.openwrt.coordinator import OpenWrtDataCoordinator

    config_entry = MagicMock()
    config_entry.options = {CONF_MQTT_PRESENCE: False}
    config_entry.data = {"host": "192.168.1.1"}
    config_entry.entry_id = "test_entry"
    config_entry.unique_id = "11:22:33:44:55:66"

    mock_client = AsyncMock()

    with patch("custom_components.openwrt.coordinator.storage.Store") as mock_store:
        mock_store.return_value.async_load = AsyncMock(
            return_value={
                "devices": {
                    "aa:bb:cc:dd:ee:01": {
                        "hostname": "test1",
                        "last_seen": 100.0,
                        "is_wireless": False,
                    }
                },
                "last_version": "23.05.0",
                "mqtt_cleanup_done": False,
                "mqtt_presence_configured": False,
            }
        )
        coord = OpenWrtDataCoordinator(hass, config_entry, mock_client)
        await coord._async_setup()

    assert coord._mqtt_presence_configured is False
    assert coord._mqtt_cleanup_done is False

    with patch.object(coord, "_async_discovery_loop") as mock_loop:
        data = OpenWrtData()
        await coord._async_filter_and_track_devices(data)
        mock_loop.assert_not_called()


async def test_mqtt_cleanup_runs_when_presence_was_previously_enabled(
    hass: HomeAssistant,
) -> None:
    """Test that cleanup loop runs when MQTT presence was previously enabled and is now disabled."""
    from custom_components.openwrt.api.base import OpenWrtData
    from custom_components.openwrt.coordinator import OpenWrtDataCoordinator

    config_entry = MagicMock()
    config_entry.options = {CONF_MQTT_PRESENCE: False}
    config_entry.data = {"host": "192.168.1.1"}
    config_entry.entry_id = "test_entry"
    config_entry.unique_id = "11:22:33:44:55:66"

    mock_client = AsyncMock()

    with patch("custom_components.openwrt.coordinator.storage.Store") as mock_store:
        mock_store.return_value.async_load = AsyncMock(
            return_value={
                "devices": {},
                "mqtt_presence_configured": True,
                "mqtt_cleanup_done": False,
            }
        )
        coord = OpenWrtDataCoordinator(hass, config_entry, mock_client)
        await coord._async_setup()

    assert coord._mqtt_presence_configured is True
    assert coord._mqtt_cleanup_done is False

    with patch.object(hass, "async_create_task") as mock_task:
        data = OpenWrtData()
        await coord._async_filter_and_track_devices(data)
        mock_task.assert_called_once()
        # Close the unawaited coroutine passed to async_create_task
        mock_task.call_args[0][0].close()


async def test_presence_templates_hostapd_variants_and_mlo(tmp_path) -> None:
    """Test hostapd-* socket discovery, iwinfo fallback, and Wi-Fi 7 MLO handling."""
    import os
    import re
    import subprocess
    from pathlib import Path

    tpl_dir = (
        Path(__file__).resolve().parents[1]
        / "custom_components"
        / "openwrt"
        / "helpers"
        / "presence_templates"
    )
    hostapd_init = (tpl_dir / "init.d" / "presence_hostapd").read_text(encoding="utf-8")
    event_sh = (tpl_dir / "scripts" / "presence_event.sh").read_text(encoding="utf-8")
    healthcheck_sh = (tpl_dir / "scripts" / "healthcheck.sh").read_text(
        encoding="utf-8"
    )
    install_sh = (tpl_dir / "scripts" / "install.sh").read_text(encoding="utf-8")

    # 1. Verify vendor hostapd-* socket paths and -p "$CTRL_DIR"
    assert "/var/run/hostapd-*/*" in hostapd_init
    assert '-p "$CTRL_DIR"' in hostapd_init
    assert "1000>&-" in hostapd_init
    assert "/var/run/hostapd-*/*" in healthcheck_sh
    assert '-p "$ctrl_dir"' in healthcheck_sh
    assert "need iwinfo" in healthcheck_sh
    assert "iwinfo" in install_sh
    assert "/var/run/hostapd-*/*" in event_sh
    assert "iwinfo" in event_sh
    assert "mld_addr=" in event_sh

    # 2. Extract and execute the initial-scan awk pipeline on mixed MLO + non-MLO output
    match = re.search(
        r"\(\s*\n\s*# Read iwinfo first.*?\n\s*\)\s*\\\s*\n\s*\| awk '(.*?)'\s*\\\s*\n\s*\| sort -u",
        hostapd_init,
        re.DOTALL,
    )
    assert match is not None
    awk_prog = match.group(1)

    sample_input = (
        "IWINFO 02:11:22:33:44:55  -45 dBm / SNR 40 dB\n"
        "IWINFO \tmld addr: 02:AA:BB:CC:DD:EE\n"
        "IWINFO AA:BB:CC:DD:EE:01  -52 dBm / SNR 35 dB\n"
        "IWINFO \tRX: 866.7 MBit/s\n"
        "IWINFO AA:BB:CC:DD:EE:02  -60 dBm / SNR 30 dB\n"
        "IW Station 02:11:22:33:44:55 (on phy0-ap0)\n"
        "IW Station aa:bb:cc:dd:ee:01 (on phy0-ap0)\n"
        "IW Station 11:22:33:44:55:99 (on phy0-ap0)\n"
    )
    res = subprocess.run(
        ["awk", awk_prog],
        input=sample_input,
        text=True,
        capture_output=True,
        check=True,
    )
    macs = sorted(set(res.stdout.strip().splitlines()))
    # MLO link MAC (02:11:22:33:44:55) must be suppressed in favor of its MLD address
    assert macs == [
        "02:aa:bb:cc:dd:ee",
        "11:22:33:44:55:99",
        "aa:bb:cc:dd:ee:01",
        "aa:bb:cc:dd:ee:02",
    ]

    # 3. Verify presence_event.sh prefers mld_addr= and falls back to link MAC (lowercased)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    pub_log = tmp_path / "pub.log"
    (bin_dir / "mosquitto_pub").write_text(
        f'#!/bin/sh\necho "$* XDG=$XDG_CONFIG_HOME" >> "{pub_log}"\n',
        encoding="utf-8",
    )
    (bin_dir / "mosquitto_pub").chmod(0o755)
    (bin_dir / "iw").write_text(
        '#!/bin/sh\necho "  channel 36 (5180 MHz)"\necho "  ssid TestNet"\n',
        encoding="utf-8",
    )
    (bin_dir / "iw").chmod(0o755)
    (bin_dir / "logger").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    (bin_dir / "logger").chmod(0o755)

    # Run only the MAC extraction logic from presence_event.sh by invoking on a temp copy
    conf = tmp_path / "presence.conf"
    mqtt_conf = tmp_path / "presence_mqtt.conf"
    dev_conf = tmp_path / "presence_devices.conf"
    conf.write_text('ROUTER_ID="ap1"\nGRACE_SECONDS=0\n', encoding="utf-8")
    mqtt_conf.write_text('BROKER="127.0.0.1"\nPORT=1883\nUSER="u"\n', encoding="utf-8")
    dev_conf.write_text("", encoding="utf-8")

    patched_event_sh = (
        event_sh.replace("/etc/presence/presence.conf", str(conf))
        .replace("/etc/presence/presence_mqtt.conf", str(mqtt_conf))
        .replace("/etc/presence/presence_devices.conf", str(dev_conf))
    )
    event_script = tmp_path / "presence_event.sh"
    event_script.write_text(patched_event_sh, encoding="utf-8")
    event_script.chmod(0o755)

    env = os.environ.copy()
    env["PATH"] = f"{bin_dir}:{env['PATH']}"

    subprocess.run(
        [
            str(event_script),
            "phy0-ap0",
            "AP-STA-CONNECTED",
            "02:11:22:33:44:55",
            "mld_addr=02:AA:BB:CC:DD:EE",
        ],
        env=env,
        check=True,
    )
    subprocess.run(
        [
            str(event_script),
            "phy0-ap0",
            "AP-STA-CONNECTED",
            "AA:BB:CC:DD:EE:01",
        ],
        env=env,
        check=True,
    )
    log_text = pub_log.read_text(encoding="utf-8")
    # mosquitto_pub reads the password from its options file, not from argv.
    assert " -P " not in log_text
    assert "XDG=/etc/presence\n" in log_text
    assert "-t presence/02_aa_bb_cc_dd_ee " in log_text
    assert "-t presence/02_11_22_33_44_55 " not in log_text
    assert "-t presence/aa_bb_cc_dd_ee_01 " in log_text


async def test_setup_flow_saves_last_mqtt_presence_choice(
    hass: HomeAssistant, run_step
) -> None:
    """Going back from a failed deploy and unticking saves MQTT presence as off.

    The failed deploy's scripts are removed from the router too.
    """
    from custom_components.openwrt.api.base import OpenWrtPermissions
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {"source": "user"}
    flow._data = {CONF_HOST: "192.0.2.1"}
    flow._permissions = OpenWrtPermissions(write_mqtt=True)
    client = AsyncMock()
    on = {
        CONF_MQTT_PRESENCE: True,
        CONF_MQTT_BROKER: "192.0.2.10",
        CONF_MQTT_PORT: 1883,
        CONF_MQTT_USERNAME: "",
        CONF_MQTT_PASSWORD: "",
    }

    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_deploy_mqtt_presence",
            return_value=(False, "FAIL: broker unreachable"),
        ),
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_remove_mqtt_presence",
            return_value=(True, None),
        ) as remove,
        patch(
            "custom_components.openwrt.config_flow.create_client", return_value=client
        ),
        patch.object(flow, "async_create_entry", return_value={}) as create_entry,
    ):
        await flow.async_step_mqtt_presence(on)
        result = await run_step(
            flow, flow.async_step_mqtt_zone({CONF_MQTT_ZONE: "zone.home"})
        )
        assert result["step_id"] == "deploy_failed"
        result = await flow.async_step_mqtt_presence()
        assert result["step_id"] == "mqtt_presence"
        await flow.async_step_mqtt_presence({**on, CONF_MQTT_PRESENCE: False})

    assert create_entry.call_args.kwargs["options"][CONF_MQTT_PRESENCE] is False
    remove.assert_awaited_once_with(client)
