"""Test the OpenWrt MQTT presence detection integration."""

from __future__ import annotations

import inspect
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from custom_components.openwrt.const import (
    CONF_MQTT_BROKER,
    CONF_MQTT_MANAGED,
    CONF_MQTT_PASSWORD,
    CONF_MQTT_PORT,
    CONF_MQTT_PRESENCE,
    CONF_MQTT_USERNAME,
    CONF_MQTT_ZONE,
    CONF_REDEPLOY_MQTT,
    DOMAIN,
)
from custom_components.openwrt.device_tracker import async_setup_entry
from custom_components.openwrt.flows.helpers import PASSWORD_UNCHANGED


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


async def test_device_tracker_skips_when_mqtt_enabled(
    hass: HomeAssistant, mock_config_entry
) -> None:
    """Test that device tracker platform skips setup if MQTT presence is enabled."""
    mock_config_entry.options = {CONF_MQTT_PRESENCE: True}

    mock_coordinator = MagicMock()
    hass.data[DOMAIN] = {mock_config_entry.entry_id: {"coordinator": mock_coordinator}}

    with patch("custom_components.openwrt.device_tracker._LOGGER.info") as mock_info:
        await async_setup_entry(hass, mock_config_entry, AsyncMock())

        mock_info.assert_called_once_with(
            "MQTT Presence Detection enabled, skipping standard device trackers for %s",
            "192.168.1.1",
        )


async def test_config_flow_mqtt_steps(
    hass: HomeAssistant, mock_config_entry, run_step
) -> None:
    """Test the MQTT presence configuration steps in the config flow."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow._data = {CONF_HOST: "192.168.1.1"}
    from custom_components.openwrt.api.base import OpenWrtPermissions

    flow._permissions = OpenWrtPermissions(write_mqtt=True)

    # 1. Show MQTT presence form
    result = await flow.async_step_mqtt_presence()
    assert result["type"].lower() == "form"
    assert result["step_id"] == "mqtt_presence"

    # 2. Submit MQTT presence details
    user_input = {
        CONF_MQTT_PRESENCE: True,
        CONF_MQTT_BROKER: "192.168.1.10",
        CONF_MQTT_PORT: 1883,
        CONF_MQTT_USERNAME: "user",
        CONF_MQTT_PASSWORD: "pass",
    }

    # Mock coordinator for permissions check
    hass.data.setdefault(DOMAIN, {})[mock_config_entry.entry_id] = {
        "coordinator": MagicMock(data=MagicMock(permissions=MagicMock(write_mqtt=True)))
    }
    created_entry_result = MagicMock()
    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_deploy_mqtt_presence",
            return_value=(True, None),
        ) as mock_deploy,
        patch(
            "custom_components.openwrt.config_flow.create_client",
            return_value=AsyncMock(),
        ),
    ):
        result = await flow.async_step_mqtt_presence(user_input)
        assert result["step_id"] == "mqtt_zone"

        # 3. Submit Zone selection
        with patch.object(
            flow, "async_create_entry", return_value=created_entry_result
        ) as mock_create_entry:
            result = await run_step(
                flow, flow.async_step_mqtt_zone({"mqtt_zone": "zone.work"})
            )

            assert mock_deploy.called
            assert mock_create_entry.called
            # Verify options passed to async_create_entry includes CONF_MQTT_ZONE
            assert (
                mock_create_entry.call_args.kwargs["options"][CONF_MQTT_ZONE]
                == "zone.work"
            )


async def test_options_flow_mqtt_redeploy(
    hass: HomeAssistant, mock_config_entry, run_step
) -> None:
    """Test the MQTT presence re-deployment in options flow."""
    from custom_components.openwrt.config_flow import OpenWrtOptionsFlow

    # Register the mock entry in hass
    mock_config_entry.add_to_hass(hass)

    flow = OpenWrtOptionsFlow(mock_config_entry)
    flow.hass = hass

    # Submit redeploy option
    user_input = {
        CONF_REDEPLOY_MQTT: True,
        CONF_MQTT_PRESENCE: True,
    }

    # Mock coordinator for permissions check
    mock_coord = MagicMock(
        data=MagicMock(permissions=MagicMock(write_mqtt=True)),
        _device_history={},
    )
    hass.data.setdefault(DOMAIN, {})[mock_config_entry.entry_id] = {
        "coordinator": mock_coord
    }
    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_deploy_mqtt_presence",
            return_value=(True, None),
        ) as mock_deploy,
        patch(
            "custom_components.openwrt.config_flow.create_client",
            return_value=AsyncMock(),
        ),
        patch(
            "custom_components.openwrt.config_flow.translation.async_get_translations",
            AsyncMock(return_value={}),
        ),
    ):
        result = await flow.async_step_init(user_input)

        # Should have gone to mqtt_presence form first to confirm/update details
        assert result["step_id"] == "options_mqtt_presence"

        # Submit the details
        result = await flow.async_step_options_mqtt_presence(user_input)
        assert result["step_id"] == "options_mqtt_zone"

        # Submit Zone selection -> goes to permissions / select devices
        result = await flow.async_step_options_mqtt_zone({"mqtt_zone": "zone.home"})
        assert result["step_id"] == "options_permissions"

        # Submit permissions -> packages
        result = await flow.async_step_options_permissions({"acknowledge": True})
        assert result["step_id"] == "options_packages"

        # Submit packages -> select devices
        result = await flow.async_step_options_packages({"track_devices": True})
        assert result["step_id"] == "options_select_devices"

        # Submit whitelist selection -> triggers deploy and finishes
        result = await run_step(
            flow,
            flow.async_step_options_select_devices(
                {"tracked_devices": ["11:22:33:44:55:66"]}
            ),
        )
        assert mock_deploy.called


async def test_options_flow_consider_home_change_triggers_redeploy(
    hass: HomeAssistant, mock_config_entry, run_step
) -> None:
    """Test that changing consider_home when MQTT is enabled auto-redeploys scripts to router."""
    from custom_components.openwrt.config_flow import OpenWrtOptionsFlow
    from custom_components.openwrt.const import CONF_CONSIDER_HOME

    mock_config_entry.options = {
        CONF_MQTT_PRESENCE: True,
        CONF_CONSIDER_HOME: 180,
    }
    mock_config_entry.add_to_hass(hass)

    flow = OpenWrtOptionsFlow(mock_config_entry)
    flow.hass = hass

    user_input = {
        CONF_MQTT_PRESENCE: True,
        CONF_CONSIDER_HOME: 300,
    }

    mock_coord = MagicMock(
        data=MagicMock(permissions=MagicMock(write_mqtt=True)),
        _device_history={},
    )
    hass.data.setdefault(DOMAIN, {})[mock_config_entry.entry_id] = {
        "coordinator": mock_coord
    }
    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_deploy_mqtt_presence",
            return_value=(True, None),
        ) as mock_deploy,
        patch(
            "custom_components.openwrt.config_flow.create_client",
            return_value=AsyncMock(),
        ),
        patch(
            "custom_components.openwrt.config_flow.translation.async_get_translations",
            AsyncMock(return_value={}),
        ),
    ):
        result = await flow.async_step_init(user_input)
        assert result["step_id"] == "options_mqtt_presence"

        result = await flow.async_step_options_mqtt_presence(user_input)
        assert result["step_id"] == "options_mqtt_zone"

        result = await flow.async_step_options_mqtt_zone({"mqtt_zone": "zone.home"})
        assert result["step_id"] == "options_permissions"

        result = await flow.async_step_options_permissions({"acknowledge": True})
        assert result["step_id"] == "options_packages"

        result = await flow.async_step_options_packages({"track_devices": True})
        assert result["step_id"] == "options_select_devices"

        result = await run_step(
            flow,
            flow.async_step_options_select_devices(
                {"tracked_devices": ["11:22:33:44:55:66"]}
            ),
        )
        assert mock_deploy.called
        # Verify consider_home parameter passed to async_deploy_mqtt_presence was 300
        assert mock_deploy.call_args.args[4] == 300


async def test_options_flow_mqtt_removal(
    hass: HomeAssistant, mock_config_entry, run_step
) -> None:
    """Test disabling MQTT presence defers removal to finalization."""
    from custom_components.openwrt.config_flow import OpenWrtOptionsFlow

    mock_config_entry.options = {CONF_MQTT_PRESENCE: True}
    mock_config_entry.add_to_hass(hass)

    flow = OpenWrtOptionsFlow(mock_config_entry)
    flow.hass = hass

    mock_coord = MagicMock(
        data=MagicMock(permissions=MagicMock(write_mqtt=True)),
        _device_history={},
    )
    hass.data.setdefault(DOMAIN, {})[mock_config_entry.entry_id] = {
        "coordinator": mock_coord
    }

    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_remove_mqtt_presence",
            AsyncMock(return_value=(True, None)),
        ) as mock_remove,
        patch(
            "custom_components.openwrt.config_flow.create_client",
            return_value=AsyncMock(),
        ),
        patch(
            "custom_components.openwrt.config_flow.translation.async_get_translations",
            AsyncMock(return_value={}),
        ),
    ):
        # 1. Disable MQTT in init
        result = await flow.async_step_init({CONF_MQTT_PRESENCE: False})
        assert result["step_id"] == "options_permissions"
        assert not mock_remove.called

        # 2. Advance to packages
        result = await flow.async_step_options_permissions({"acknowledge": True})
        assert result["step_id"] == "options_packages"
        assert not mock_remove.called

        # 3. Finalize from packages step
        result = await run_step(
            flow, flow.async_step_options_packages({"track_devices": False})
        )
        assert result["type"] in ("create_entry", "CREATE_ENTRY")
        assert mock_remove.called


async def test_options_flow_mqtt_disable_in_substep(
    hass: HomeAssistant, mock_config_entry, run_step
) -> None:
    """Test disabling MQTT presence in options_mqtt_presence sub-step correctly removes presence."""
    from custom_components.openwrt.config_flow import OpenWrtOptionsFlow

    stored = "kept-" + mock_config_entry.entry_id
    mock_config_entry.options = {CONF_MQTT_PRESENCE: True, CONF_MQTT_PASSWORD: stored}
    mock_config_entry.add_to_hass(hass)

    flow = OpenWrtOptionsFlow(mock_config_entry)
    flow.hass = hass

    mock_coord = MagicMock(
        data=MagicMock(permissions=MagicMock(write_mqtt=True)),
        _device_history={},
    )
    hass.data.setdefault(DOMAIN, {})[mock_config_entry.entry_id] = {
        "coordinator": mock_coord
    }

    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_remove_mqtt_presence",
            AsyncMock(return_value=(True, None)),
        ) as mock_remove,
        patch(
            "custom_components.openwrt.config_flow.create_client",
            return_value=AsyncMock(),
        ),
        patch(
            "custom_components.openwrt.config_flow.translation.async_get_translations",
            AsyncMock(return_value={}),
        ),
    ):
        # Trigger redeploy to enter sub-step options_mqtt_presence
        result = await flow.async_step_init(
            {CONF_MQTT_PRESENCE: True, CONF_REDEPLOY_MQTT: True}
        )
        assert result["step_id"] == "options_mqtt_presence"

        # Disable MQTT in sub-step
        # The form's password field still holds the placeholder.
        result = await flow.async_step_options_mqtt_presence(
            {CONF_MQTT_PRESENCE: False, CONF_MQTT_PASSWORD: PASSWORD_UNCHANGED}
        )
        assert result["step_id"] == "options_permissions"
        assert not mock_remove.called

        # Finalize
        result = await flow.async_step_options_permissions({"acknowledge": True})
        result = await run_step(
            flow, flow.async_step_options_packages({"track_devices": False})
        )
        assert result["type"] in ("create_entry", "CREATE_ENTRY")
        assert result["data"][CONF_MQTT_PASSWORD] == stored
        assert mock_remove.called


async def test_options_flow_mqtt_removal_failure(
    hass: HomeAssistant, mock_config_entry, run_step
) -> None:
    """Test that failed removal stops entry creation and shows retry form."""
    from custom_components.openwrt.config_flow import OpenWrtOptionsFlow

    mock_config_entry.options = {CONF_MQTT_PRESENCE: True}
    mock_config_entry.add_to_hass(hass)

    flow = OpenWrtOptionsFlow(mock_config_entry)
    flow.hass = hass

    mock_coord = MagicMock(
        data=MagicMock(permissions=MagicMock(write_mqtt=True)),
        _device_history={},
    )
    hass.data.setdefault(DOMAIN, {})[mock_config_entry.entry_id] = {
        "coordinator": mock_coord
    }

    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_remove_mqtt_presence",
            AsyncMock(return_value=(False, "SSH Connection Refused")),
        ) as mock_remove,
        patch(
            "custom_components.openwrt.config_flow.create_client",
            return_value=AsyncMock(),
        ),
        patch(
            "custom_components.openwrt.config_flow.translation.async_get_translations",
            AsyncMock(return_value={}),
        ),
    ):
        result = await flow.async_step_init({CONF_MQTT_PRESENCE: False})
        result = await flow.async_step_options_permissions({"acknowledge": True})
        result = await run_step(
            flow, flow.async_step_options_packages({"track_devices": False})
        )

        assert result["step_id"] == "options_remove_failed"
        assert mock_remove.called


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


async def test_reconfigure_turning_mqtt_presence_off_removes_it(
    hass: HomeAssistant,
) -> None:
    """Reconfigure shows MQTT presence as it is, and unticking it removes it."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    entry = MagicMock()
    entry.entry_id = "test_entry"
    entry.data = {CONF_HOST: "192.0.2.1", CONF_USERNAME: "root"}
    entry.options = {CONF_MQTT_PRESENCE: True, CONF_MQTT_BROKER: "192.0.2.10"}
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {"source": "reconfigure"}
    flow._data = {**entry.data, **entry.options}
    client = AsyncMock()

    form = await flow.async_step_mqtt_presence()
    toggle = next(k for k in form["data_schema"].schema if k == CONF_MQTT_PRESENCE)
    assert toggle.default() is True

    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_remove_mqtt_presence",
            return_value=(True, None),
        ) as remove,
        patch(
            "custom_components.openwrt.config_flow.create_client", return_value=client
        ),
        patch.object(flow, "_get_reconfigure_entry", create=True, return_value=entry),
        patch.object(hass.config_entries, "async_update_entry") as update_entry,
        patch.object(hass.config_entries, "async_reload", AsyncMock()),
    ):
        await flow.async_step_mqtt_presence({CONF_MQTT_PRESENCE: False})

    assert update_entry.call_args.kwargs["options"][CONF_MQTT_PRESENCE] is False
    remove.assert_awaited_once_with(client)


async def test_reconfigure_turning_tracking_off_removes_mqtt_presence(
    hass: HomeAssistant,
) -> None:
    """Unticking Device Tracking in reconfigure turns MQTT presence off with it."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow
    from custom_components.openwrt.const import CONF_TRACK_DEVICES

    entry = MagicMock()
    entry.data = {CONF_HOST: "192.0.2.1", CONF_USERNAME: "root"}
    entry.options = {CONF_TRACK_DEVICES: True, CONF_MQTT_PRESENCE: True}
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {"source": "reconfigure"}
    flow._data = {**entry.data, **entry.options}
    flow._packages = MagicMock()
    client = AsyncMock()

    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_remove_mqtt_presence",
            return_value=(True, None),
        ) as remove,
        patch(
            "custom_components.openwrt.config_flow.create_client", return_value=client
        ),
        patch.object(flow, "_get_reconfigure_entry", create=True, return_value=entry),
        patch.object(hass.config_entries, "async_update_entry") as update_entry,
        patch.object(hass.config_entries, "async_reload", AsyncMock()),
    ):
        await flow.async_step_packages({CONF_TRACK_DEVICES: False})

    assert update_entry.call_args.kwargs["options"][CONF_MQTT_PRESENCE] is False
    remove.assert_awaited_once_with(client)


async def test_reconfigure_failed_redeploy_keeps_running_presence(
    hass: HomeAssistant, run_step
) -> None:
    """A failed redeploy leaves a reconfigured entry's deployment alone."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    entry = MagicMock()
    entry.options = {CONF_MQTT_PRESENCE: True}
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {"source": "reconfigure"}
    flow._data = {
        CONF_HOST: "192.0.2.1",
        CONF_MQTT_PRESENCE: True,
        CONF_MQTT_ZONE: "zone.work",
    }

    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_deploy_mqtt_presence",
            return_value=(False, "FAIL: apk update"),
        ),
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_remove_mqtt_presence",
        ) as remove,
        patch(
            "custom_components.openwrt.config_flow.create_client",
            return_value=AsyncMock(),
        ),
        patch.object(flow, "_get_reconfigure_entry", create=True, return_value=entry),
    ):
        result = await run_step(flow, flow.async_step_do_deploy_mqtt_presence())

    assert result["step_id"] == "deploy_failed"
    remove.assert_not_called()


async def test_reconfigure_back_to_saved_values_after_a_failed_deploy_redeploys(
    hass: HomeAssistant, run_step
) -> None:
    """A failed try rewrote the router's settings, so the saved ones go back."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    saved = {
        CONF_MQTT_PRESENCE: True,
        CONF_MQTT_BROKER: "192.0.2.10",
        CONF_MQTT_PORT: 1883,
        CONF_MQTT_USERNAME: "router",
        CONF_MQTT_PASSWORD: "stored-mqtt-password",
        CONF_MQTT_MANAGED: False,
        CONF_MQTT_ZONE: "zone.home",
    }
    entry = MagicMock(options=saved)
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {"source": "reconfigure"}
    flow._permissions = MagicMock(write_mqtt=True)
    flow._data = {CONF_HOST: "192.0.2.1", **saved, CONF_MQTT_BROKER: "192.0.2.11"}

    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_deploy_mqtt_presence",
            side_effect=[(False, "FAIL: healthcheck"), (True, None)],
        ) as deploy,
        patch(
            "custom_components.openwrt.config_flow.create_client",
            return_value=AsyncMock(),
        ),
        patch.object(flow, "_get_reconfigure_entry", create=True, return_value=entry),
        patch.object(flow, "_create_entry", return_value="saved"),
    ):
        result = await run_step(flow, flow.async_step_do_deploy_mqtt_presence())
        assert result["step_id"] == "deploy_failed"
        # The menu's "back" option opens the MQTT presence step
        await flow.async_step_mqtt_presence(
            {
                CONF_MQTT_PRESENCE: True,
                CONF_MQTT_BROKER: "192.0.2.10",
                CONF_MQTT_PORT: 1883,
                CONF_MQTT_USERNAME: "router",
                CONF_MQTT_PASSWORD: PASSWORD_UNCHANGED,
            }
        )
        assert flow._data == {CONF_HOST: "192.0.2.1", **saved}
        result = await run_step(
            flow, flow.async_step_mqtt_zone({CONF_MQTT_ZONE: "zone.home"})
        )
        assert result == "saved"

    assert [call.args[2]["broker"] for call in deploy.call_args_list] == [
        "192.0.2.11",
        "192.0.2.10",
    ]


async def test_reconfigure_keeping_mqtt_presence_leaves_the_router_alone(
    hass: HomeAssistant,
) -> None:
    """A reconfigure that keeps MQTT presence on never removes its scripts."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    entry = MagicMock()
    entry.data = {CONF_HOST: "192.0.2.1"}
    entry.options = {CONF_MQTT_PRESENCE: True}
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {"source": "reconfigure"}
    flow._data = {**entry.data, **entry.options}

    with (
        patch.object(flow, "_async_remove_mqtt_presence", AsyncMock()) as remove,
        patch.object(flow, "_get_reconfigure_entry", create=True, return_value=entry),
        patch.object(hass.config_entries, "async_update_entry") as update_entry,
        patch.object(hass.config_entries, "async_reload", AsyncMock()),
    ):
        await flow._create_entry()

    assert update_entry.call_args.kwargs["options"][CONF_MQTT_PRESENCE] is True
    remove.assert_not_awaited()


@pytest.mark.parametrize(
    ("options_flow", "step", "failed", "retry", "back"),
    [
        (
            False,
            "do_deploy_mqtt_presence",
            "deploy_failed",
            "do_deploy_mqtt_presence",
            "mqtt_presence",
        ),
        (
            True,
            "options_do_deploy_mqtt_presence",
            "options_deploy_failed",
            "options_do_deploy_mqtt_presence",
            "options_mqtt_presence",
        ),
        (
            True,
            "options_do_remove_mqtt_presence",
            "options_remove_failed",
            "options_do_remove_mqtt_presence",
            "init",
        ),
        (
            True,
            "options_do_redeploy_user",
            "options_redeploy_user_failed",
            "options_redeploy_user",
            "init",
        ),
    ],
)
async def test_failed_router_change_offers_retry_and_back(
    hass: HomeAssistant, run_step, options_flow, step, failed, retry, back
) -> None:
    """A failed router change shows the error with a Retry and a Back choice."""
    from custom_components.openwrt.config_flow import (
        OpenWrtConfigFlow,
        OpenWrtOptionsFlow,
    )

    if options_flow:
        entry = MagicMock(
            entry_id="e",
            title="router",
            data={CONF_HOST: "192.0.2.1", CONF_USERNAME: "ha", CONF_PASSWORD: "pw"},
            options={},
        )
        flow = OpenWrtOptionsFlow(entry)
        flow._root_credentials = {CONF_USERNAME: "root", CONF_PASSWORD: "pw"}
    else:
        flow = OpenWrtConfigFlow()
        flow.context = {"source": "user"}
        flow._data = {CONF_HOST: "192.0.2.1"}
    flow.hass = hass

    client = AsyncMock()
    client.provision_user.return_value = (False, "boom")
    helpers = "custom_components.openwrt.helpers.mqtt_presence"
    with (
        patch(f"{helpers}.async_deploy_mqtt_presence", return_value=(False, "boom")),
        patch(f"{helpers}.async_remove_mqtt_presence", return_value=(False, "boom")),
        patch(
            "custom_components.openwrt.config_flow.create_client", return_value=client
        ),
    ):
        result = await run_step(flow, getattr(flow, f"async_step_{step}")())

    assert result["type"] == "MENU"
    assert result["step_id"] == failed
    assert result["menu_options"] == [retry, back]
    assert result["description_placeholders"] == {"error": "boom"}
    # Home Assistant needs a step for the menu itself and for each choice,
    # and calls the chosen one with None.
    for step_id in (failed, *result["menu_options"]):
        inspect.signature(getattr(flow, f"async_step_{step_id}")).bind(None)


@pytest.mark.parametrize("source", ["user", "reconfigure"])
async def test_mqtt_step_without_tracking_saves_presence_off(
    hass: HomeAssistant, source: str
) -> None:
    """Without the packages step, Device Tracking off still turns presence off."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow
    from custom_components.openwrt.const import CONF_TRACK_DEVICES

    entry = MagicMock()
    entry.data = {CONF_HOST: "192.0.2.1", CONF_USERNAME: "root"}
    entry.options = {CONF_TRACK_DEVICES: False, CONF_MQTT_PRESENCE: True}
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {"source": source}
    flow._data = {**entry.data, **entry.options}
    flow._packages = None  # The router's packages couldn't be read.
    client = AsyncMock()

    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_remove_mqtt_presence",
            return_value=(True, None),
        ) as remove,
        patch(
            "custom_components.openwrt.config_flow.create_client", return_value=client
        ),
        patch.object(flow, "_get_reconfigure_entry", create=True, return_value=entry),
        patch.object(flow, "async_create_entry") as create_entry,
        patch.object(hass.config_entries, "async_update_entry") as update_entry,
        patch.object(hass.config_entries, "async_reload", AsyncMock()),
    ):
        await flow.async_step_permissions({"acknowledge": True})

    saved = update_entry if source == "reconfigure" else create_entry
    assert saved.call_args.kwargs["options"][CONF_MQTT_PRESENCE] is False
    assert remove.await_count == (source == "reconfigure")


@pytest.mark.parametrize(
    "failure",
    [{"return_value": (False, "rm failed")}, {"side_effect": OSError("refused")}],
)
async def test_reconfigure_saves_nothing_when_removal_fails(
    hass: HomeAssistant, failure: dict
) -> None:
    """A presence the router still runs stays saved, so the user can retry."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    entry = MagicMock()
    entry.data = {CONF_HOST: "192.0.2.1", CONF_USERNAME: "root"}
    entry.options = {CONF_MQTT_PRESENCE: True}
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {"source": "reconfigure"}
    flow._data = {**entry.data, **entry.options}

    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_remove_mqtt_presence",
            **failure,
        ),
        patch(
            "custom_components.openwrt.config_flow.create_client",
            return_value=AsyncMock(),
        ),
        patch.object(flow, "_get_reconfigure_entry", create=True, return_value=entry),
        patch.object(hass.config_entries, "async_update_entry") as update_entry,
        patch.object(hass.config_entries, "async_reload", AsyncMock()),
    ):
        result = await flow.async_step_mqtt_presence({CONF_MQTT_PRESENCE: False})

    assert result["reason"] == "mqtt_remove_failed"
    update_entry.assert_not_called()


async def test_options_without_packages_removes_presence_when_tracking_off(
    hass: HomeAssistant, mock_config_entry
) -> None:
    """Saving options without the packages step still applies the tracking rule."""
    from custom_components.openwrt.config_flow import OpenWrtOptionsFlow
    from custom_components.openwrt.const import CONF_TRACK_DEVICES

    mock_config_entry.options = {CONF_TRACK_DEVICES: False, CONF_MQTT_PRESENCE: True}
    flow = OpenWrtOptionsFlow(mock_config_entry)
    flow.hass = hass
    flow._packages = None

    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_remove_mqtt_presence",
            AsyncMock(return_value=(True, None)),
        ) as remove,
        patch(
            "custom_components.openwrt.config_flow.create_client",
            return_value=AsyncMock(),
        ),
    ):
        result = await flow.async_step_options_permissions({"acknowledge": True})

    assert result["data"][CONF_MQTT_PRESENCE] is False
    remove.assert_awaited_once()


async def test_reconfigure_without_presence_changes_skips_the_deploy(
    hass: HomeAssistant,
) -> None:
    """Clicking through reconfigure leaves a running deployment alone."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    entry = MagicMock()
    entry.data = {CONF_HOST: "192.0.2.1"}
    entry.options = {CONF_MQTT_PRESENCE: True, CONF_MQTT_BROKER: "192.0.2.5"}
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {"source": "reconfigure"}
    flow._data = {**entry.data, **entry.options}

    with (
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_deploy_mqtt_presence",
        ) as deploy,
        patch.object(flow, "_get_reconfigure_entry", create=True, return_value=entry),
        patch.object(hass.config_entries, "async_update_entry") as update_entry,
        patch.object(hass.config_entries, "async_reload", AsyncMock()),
    ):
        result = await flow.async_step_do_deploy_mqtt_presence()

    assert result["reason"] == "reconfigure_successful"
    assert update_entry.call_args.kwargs["options"][CONF_MQTT_PRESENCE] is True
    deploy.assert_not_called()


def test_healthcheck_reads_the_password_from_mosquittos_options() -> None:
    """presence_mqtt.conf has no password, and argv would show it in ps."""
    from pathlib import Path

    script = (
        Path(__file__).parents[1]
        / "custom_components/openwrt/helpers/presence_templates/scripts/healthcheck.sh"
    ).read_text(encoding="utf-8")

    assert "PASS" not in script
    assert "export XDG_CONFIG_HOME" in script
