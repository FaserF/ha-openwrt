"""Test the OpenWrt MQTT presence detection integration."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from custom_components.openwrt.const import (
    CONF_MQTT_PRESENCE,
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


async def test_options_flow_combined_redeploy_user_and_mqtt(
    hass: HomeAssistant, mock_config_entry, run_step
) -> None:
    """Test that requesting user redeploy and MQTT redeploy processes both sequentially."""
    from custom_components.openwrt.config_flow import OpenWrtOptionsFlow
    from custom_components.openwrt.const import CONF_REDEPLOY_USER

    mock_config_entry.options = {CONF_MQTT_PRESENCE: False}
    mock_config_entry.add_to_hass(hass)

    flow = OpenWrtOptionsFlow(mock_config_entry)
    flow.hass = hass

    with (
        patch(
            "custom_components.openwrt.config_flow.create_client",
            return_value=AsyncMock(provision_user=AsyncMock(return_value=(True, None))),
        ),
        patch(
            "custom_components.openwrt.config_flow.translation.async_get_translations",
            AsyncMock(return_value={}),
        ),
    ):
        # 1. Enable MQTT AND request redeploy user simultaneously
        result = await flow.async_step_init(
            {CONF_MQTT_PRESENCE: True, CONF_REDEPLOY_USER: True}
        )
        # Should go to options_redeploy_user first
        assert result["step_id"] == "options_redeploy_user"

        # 2. Provide root credentials for user redeploy
        result = await run_step(
            flow,
            flow.async_step_options_redeploy_user(
                {"username": "root", "password": "password"}
            ),
        )
        # Should transition to options_mqtt_presence next instead of skipping MQTT!
        assert result["step_id"] == "options_mqtt_presence"


async def test_options_flow_redeploy_user_failure(
    hass, mock_config_entry, run_step
) -> None:
    """A failed user redeploy shows the error and offers the root login or the options."""
    from custom_components.openwrt.config_flow import OpenWrtOptionsFlow

    flow = OpenWrtOptionsFlow(mock_config_entry)
    flow.hass = hass

    with patch(
        "custom_components.openwrt.config_flow.create_client",
        return_value=AsyncMock(
            provision_user=AsyncMock(return_value=(False, "Access denied"))
        ),
    ):
        result = await run_step(
            flow,
            flow.async_step_options_redeploy_user(
                {"username": "root", "password": "wrong"}
            ),
        )

    assert result["step_id"] == "options_redeploy_user_failed"
    assert result["menu_options"] == ["options_redeploy_user", "init"]
    assert result["description_placeholders"] == {"error": "Access denied"}


async def test_should_redeploy_mqtt_presence_helper() -> None:
    """Test the should_redeploy_mqtt_presence helper with various option changes."""
    from custom_components.openwrt.config_flow import should_redeploy_mqtt_presence
    from custom_components.openwrt.const import (
        CONF_CONSIDER_HOME,
        CONF_MQTT_BROKER,
        CONF_MQTT_PRESENCE,
        CONF_MQTT_ZONE,
        CONF_TRACKED_DEVICES,
    )

    current = {
        CONF_MQTT_PRESENCE: True,
        CONF_CONSIDER_HOME: 180,
        CONF_MQTT_ZONE: "zone.home",
    }

    # No changes
    assert not should_redeploy_mqtt_presence(
        current, {CONF_MQTT_PRESENCE: True, CONF_CONSIDER_HOME: 180}
    )

    # Newly enabled
    assert should_redeploy_mqtt_presence(
        {CONF_MQTT_PRESENCE: False}, {CONF_MQTT_PRESENCE: True}
    )

    # consider_home changed
    assert should_redeploy_mqtt_presence(
        current, {CONF_MQTT_PRESENCE: True, CONF_CONSIDER_HOME: 300}
    )

    # zone changed
    assert should_redeploy_mqtt_presence(
        current, {CONF_MQTT_PRESENCE: True, CONF_MQTT_ZONE: "zone.work"}
    )

    # broker changed
    assert should_redeploy_mqtt_presence(
        current, {CONF_MQTT_PRESENCE: True, CONF_MQTT_BROKER: "1.2.3.4"}
    )

    # tracked devices changed
    assert should_redeploy_mqtt_presence(
        current,
        {CONF_MQTT_PRESENCE: True, CONF_TRACKED_DEVICES: ["AA:BB:CC:DD:EE:FF"]},
    )


async def test_deploy_helper_success(hass: HomeAssistant) -> None:
    """Test the deployment helper logic using local templates."""
    from custom_components.openwrt.helpers.mqtt_presence import (
        TEMPLATES_DIR,
        async_deploy_mqtt_presence,
    )

    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))

    mock_client = AsyncMock()
    mock_client.execute_command.return_value = (
        "OK: presence_hostapd enabled and restarted"
    )
    mqtt_config = {
        "broker": "127.0.0.1",
        "port": 1883,
        "username": "u",
        "password": "S3cret PW",
    }

    success, error = await async_deploy_mqtt_presence(hass, mock_client, mqtt_config)

    assert success is True
    assert error is None
    # Verify commands were called
    mock_client.execute_command.assert_any_call("mkdir -p /etc/presence")
    assert mock_client.execute_command.call_count >= 10

    # The password goes only to mosquitto's options file, created private.
    cmds = [c.args[0] for c in mock_client.execute_command.call_args_list]
    assert [c for c in cmds if "S3cret" in c] == [
        "umask 077 && cat <<'EOF' > /etc/presence/mosquitto_pub\n"
        + (TEMPLATES_DIR / "conf" / "mosquitto_pub")
        .read_text(encoding="utf-8")
        .replace("$PASSWORD_OPTION", "-P S3cret PW")
        .rstrip("\n")
        + "\nEOF"
    ]
    assert any("ln -sf mosquitto_pub /etc/presence/mosquitto_sub" in c for c in cmds)
    assert " -P " not in (TEMPLATES_DIR / "scripts" / "presence_event.sh").read_text(
        encoding="utf-8"
    )


async def test_deploy_helper_empty_password(hass: HomeAssistant) -> None:
    """No password writes no -P, which mosquitto rejects without a value."""
    from custom_components.openwrt.helpers.mqtt_presence import (
        async_deploy_mqtt_presence,
    )

    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))
    mock_client = AsyncMock()
    mock_client.execute_command.return_value = "OK"
    mqtt_config = {"broker": "127.0.0.1", "port": 1883, "username": "", "password": ""}

    assert await async_deploy_mqtt_presence(hass, mock_client, mqtt_config) == (
        True,
        None,
    )
    options = next(
        c.args[0]
        for c in mock_client.execute_command.call_args_list
        if "> /etc/presence/mosquitto_pub" in c.args[0]
    )
    assert "-P" not in options


@pytest.mark.parametrize("password", ["p\n-h 192.0.2.99", "p\r", "é" * 510])
async def test_deploy_helper_rejects_unsafe_password(
    hass: HomeAssistant, password: str
) -> None:
    """mosquitto would read a line break or a line over 1023 bytes as more options."""
    from custom_components.openwrt.helpers.mqtt_presence import (
        async_deploy_mqtt_presence,
    )

    mock_client = AsyncMock()
    mqtt_config = {
        "broker": "127.0.0.1",
        "port": 1883,
        "username": "u",
        "password": password,
    }

    success, error = await async_deploy_mqtt_presence(hass, mock_client, mqtt_config)

    assert success is False
    assert "line breaks" in error
    mock_client.execute_command.assert_not_called()


async def test_deploy_helper_accepts_1019_byte_password(hass: HomeAssistant) -> None:
    """1019 bytes plus "-P " and the line break fill mosquitto's 1023-byte read."""
    from custom_components.openwrt.helpers.mqtt_presence import (
        async_deploy_mqtt_presence,
    )

    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))
    mock_client = AsyncMock()
    mock_client.execute_command.return_value = "OK"
    mqtt_config = {"broker": "127.0.0.1", "port": 1883, "username": "u"}

    mqtt_config["password"] = "é" * 509 + "a"
    assert await async_deploy_mqtt_presence(hass, mock_client, mqtt_config) == (
        True,
        None,
    )


async def test_deploy_helper_install_failure(hass: HomeAssistant) -> None:
    """Test that deployment fails when install.sh reports failure."""
    from custom_components.openwrt.helpers.mqtt_presence import (
        async_deploy_mqtt_presence,
    )

    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))

    mock_client = AsyncMock()
    # Simulate healthcheck failure inside install.sh
    mock_client.execute_command.side_effect = lambda cmd: (
        "FAIL: no hostapd control socket responds to ping in /var/run/hostapd/"
        if "install.sh" in cmd
        else "OK"
    )
    mqtt_config = {
        "broker": "127.0.0.1",
        "port": 1883,
        "username": "u",
        "password": "p",
    }

    success, error = await async_deploy_mqtt_presence(hass, mock_client, mqtt_config)

    assert success is False
    assert "FAIL: no hostapd control socket responds to ping" in error


async def test_deploy_helper_with_whitelist_and_consider_home(
    hass: HomeAssistant,
) -> None:
    """Test deploying presence with tracked_devices whitelist and consider_home grace period."""
    from custom_components.openwrt.helpers.mqtt_presence import (
        async_deploy_mqtt_presence,
    )

    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))

    mock_client = AsyncMock()
    mock_client.host = "192.168.1.1"
    mqtt_config = {
        "broker": "127.0.0.1",
        "port": 1883,
        "username": "u",
        "password": "p",
    }

    executed_cmds = []

    async def capture_cmd(cmd):
        executed_cmds.append(cmd)
        return "OK"

    mock_client.execute_command.side_effect = capture_cmd

    tracked = ["11:22:33:44:55:66", "aa-bb-cc-dd-ee-ff"]
    success, error = await async_deploy_mqtt_presence(
        hass, mock_client, mqtt_config, tracked_devices=tracked, consider_home=120
    )

    assert success is True
    assert error is None

    # Verify presence.conf was written with ROUTER_ID, GRACE_SECONDS=120 and ZONE_ENTITY='zone.home'
    presence_conf_cmd = next(
        c for c in executed_cmds if "cat <<'EOF' > /etc/presence/presence.conf" in c
    )
    assert (
        "ROUTER_ID=192.168.1.1" in presence_conf_cmd
        or "ROUTER_ID='192.168.1.1'" in presence_conf_cmd
    )
    assert (
        "GRACE_SECONDS=120" in presence_conf_cmd
        or "GRACE_SECONDS='120'" in presence_conf_cmd
    )
    assert (
        "ZONE_ENTITY=zone.home" in presence_conf_cmd
        or "ZONE_ENTITY='zone.home'" in presence_conf_cmd
    )

    # Test consider_home=0 (valid zero grace period)
    executed_cmds.clear()
    success, error = await async_deploy_mqtt_presence(
        hass, mock_client, mqtt_config, tracked_devices=tracked, consider_home=0
    )
    assert success is True
    assert error is None
    presence_conf_cmd_zero = next(
        c for c in executed_cmds if "cat <<'EOF' > /etc/presence/presence.conf" in c
    )
    assert (
        "GRACE_SECONDS=0" in presence_conf_cmd_zero
        or "GRACE_SECONDS='0'" in presence_conf_cmd_zero
    )

    # Verify presence_devices.conf was written with formatted MAC entries and lowercase topic
    dev_conf_cmd = next(
        c
        for c in executed_cmds
        if "cat <<'EOF' > /etc/presence/presence_devices.conf" in c
    )
    assert "11:22:33:44:55:66 presence/11_22_33_44_55_66" in dev_conf_cmd
    assert "aa:bb:cc:dd:ee:ff presence/aa_bb_cc_dd_ee_ff" in dev_conf_cmd

    # Verify presence_event.sh formats JSON payload with in_zones and connected_ap
    event_sh_cmd = next(
        c for c in executed_cmds if "cat <<'EOF' > /etc/presence/presence_event.sh" in c
    )
    assert 'payload="{\\"in_zones\\":[\\"$' in event_sh_cmd
    assert '\\"connected_ap\\":\\"${ROUTER_ID}\\"' in event_sh_cmd
    assert '\\"band\\":\\"${band}\\"' in event_sh_cmd
    assert '\\"ssid\\":\\"${ssid}\\"' in event_sh_cmd
    assert '\\"interface\\":\\"${IFACE:-}\\"' in event_sh_cmd
    assert "is_owned_by_other_ap" in event_sh_cmd
    assert '-t "${TOPIC}/attributes"' in event_sh_cmd


async def test_mqtt_discovery_cleanup_no_colons(hass: HomeAssistant) -> None:
    """Test that MQTT discovery cleanup topics never contain colons."""
    from custom_components.openwrt.coordinator import OpenWrtDataCoordinator

    config_entry = MagicMock()
    config_entry.options = {}
    config_entry.data = {
        "host": "192.168.1.1",
        "username": "root",
        "password": "password",
    }
    config_entry.entry_id = "test_entry"

    mock_client = AsyncMock()

    with patch("custom_components.openwrt.coordinator.storage.Store") as mock_store:
        mock_store.return_value.async_load = AsyncMock(return_value={})
        coordinator = OpenWrtDataCoordinator(hass, config_entry, mock_client)

    # Set router_id (which has colons)
    coordinator.router_id = "11:22:33:44:55:66"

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
        # Discovery topics must not contain colons
        if "device_tracker" in topic:
            assert ":" not in topic, f"Topic '{topic}' contains colons"
