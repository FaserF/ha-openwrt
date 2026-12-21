"""Tests for the broker login MQTT presence creates and manages itself."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import probatio
import pytest
from homeassistant.auth.providers import homeassistant as auth_ha
from homeassistant.helpers import config_validation as cv

from custom_components.openwrt import async_remove_entry
from custom_components.openwrt.const import (
    CONF_MQTT_BROKER,
    CONF_MQTT_MANAGED,
    CONF_MQTT_PASSWORD,
    CONF_MQTT_PORT,
    CONF_MQTT_PRESENCE,
    CONF_MQTT_USERNAME,
    CONF_REDEPLOY_MQTT,
    DOMAIN,
)
from custom_components.openwrt.flows.helpers import (
    PASSWORD_UNCHANGED,
    mqtt_presence_schema,
)
from custom_components.openwrt.helpers import mqtt_broker
from custom_components.openwrt.helpers.mqtt_broker import (
    BrokerDefaults,
)

MANAGED = BrokerDefaults(broker="192.0.2.10", port=1883, managed=True)
# Random per run: no password literal for secret scanners to flag.
USERNAME = "openwrt-r"
PASSWORD = mqtt_broker.generate_broker_password()
OLD_PASSWORD = mqtt_broker.generate_broker_password()
EXTERNAL = BrokerDefaults(broker="broker.example", port=1883, managed=False)

MANAGED_OPTIONS = {
    CONF_MQTT_PRESENCE: True,
    CONF_MQTT_MANAGED: True,
    CONF_MQTT_USERNAME: USERNAME,
    CONF_MQTT_PASSWORD: PASSWORD,
}


def _hass_with_mqtt(broker: str | None, hassio: bool = True) -> MagicMock:
    hass = MagicMock()
    hass.config.components = {"hassio", "mqtt"} if hassio else {"mqtt"}
    entries = [] if broker is None else [MagicMock(data={"broker": broker})]
    hass.config_entries.async_entries = MagicMock(return_value=entries)
    return hass


def _form(current: dict) -> dict:
    """Serialize the MQTT presence form the way the REST API does."""
    serialized = probatio.to_field_list(
        mqtt_presence_schema(current, EXTERNAL, enabled=True),
        custom_serializer=cv.custom_serializer,
    )
    return {field["name"]: field for field in serialized}


def _auth(user=None, valid: bool = False, exists: bool = False):
    hass = MagicMock()
    hass.auth.async_get_user_by_credentials = AsyncMock(return_value=user)
    hass.auth.async_create_user = AsyncMock(return_value=MagicMock(id="new"))
    hass.auth.async_link_user = AsyncMock()
    hass.auth.async_remove_user = AsyncMock()
    provider = MagicMock()
    provider.async_get_or_create_credentials = AsyncMock(return_value="creds")
    provider.async_validate_login = AsyncMock(
        side_effect=None if valid else auth_ha.InvalidAuth
    )
    provider.async_add_auth = AsyncMock(
        side_effect=auth_ha.InvalidUser if exists else None
    )
    provider.async_change_password = AsyncMock()
    provider.async_remove_auth = AsyncMock(side_effect=auth_ha.InvalidUser)
    patcher = patch.object(auth_ha, "async_get_provider", return_value=provider)
    return hass, provider, patcher


def _entry(options):
    entry = MagicMock()
    entry.title = "router"
    entry.options = options
    return entry


def _options_flow(hass, options):
    from custom_components.openwrt.config_flow import OpenWrtOptionsFlow

    entry = MagicMock()
    entry.entry_id = "e"
    entry.title = "kitchen"
    entry.data = {"host": "192.0.2.1"}
    entry.options = options
    flow = OpenWrtOptionsFlow(entry)
    flow.hass = hass
    flow._permissions = MagicMock(write_mqtt=True)
    hass.data.setdefault(DOMAIN, {})
    return flow


@pytest.mark.parametrize(
    ("submitted", "deployed"),
    [
        (PASSWORD_UNCHANGED, PASSWORD),
        (OLD_PASSWORD, OLD_PASSWORD),
        (None, ""),  # cleared: the frontend leaves the field out
    ],
)
async def test_options_redeploy_deploys_resolved_password(
    hass, run_step, submitted: str | None, deployed: str
) -> None:
    """The router and the entry get the real password, never the placeholder."""
    current = {
        CONF_MQTT_PRESENCE: True,
        CONF_MQTT_USERNAME: "me",
        CONF_MQTT_PASSWORD: PASSWORD,
    }
    flow = _options_flow(hass, current)
    flow._options = {**current, CONF_REDEPLOY_MQTT: True}
    form = {
        CONF_MQTT_PRESENCE: True,
        CONF_MQTT_BROKER: "broker.example",
        CONF_MQTT_PORT: 1883,
        CONF_MQTT_USERNAME: "me",
    }
    if submitted is not None:
        form[CONF_MQTT_PASSWORD] = submitted
    base = "custom_components.openwrt.flows.options_mqtt"
    deploy = AsyncMock(return_value=(True, None))
    with (
        patch(f"{base}.async_get_broker_defaults", AsyncMock(return_value=EXTERNAL)),
        patch(
            "custom_components.openwrt.config_flow.create_client",
            MagicMock(return_value=AsyncMock()),
        ),
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_deploy_mqtt_presence",
            deploy,
        ),
    ):
        await flow.async_step_options_mqtt_presence(form)
        result = await run_step(flow, flow.async_step_options_do_deploy_mqtt_presence())
    assert result["type"] == "CREATE_ENTRY"
    assert deploy.await_args.args[2]["password"] == deployed
    assert result["data"][CONF_MQTT_PASSWORD] == deployed


async def test_options_disable_after_failed_deploy_keeps_saved_login(
    hass, run_step
) -> None:
    """Going back from a failed deploy and turning presence off saves no new login."""
    saved = {
        CONF_MQTT_PRESENCE: True,
        CONF_MQTT_BROKER: "broker.example",
        CONF_MQTT_PORT: 1883,
        CONF_MQTT_USERNAME: "me",
        CONF_MQTT_PASSWORD: PASSWORD,
    }
    flow = _options_flow(hass, saved)
    flow._options = {**saved, CONF_REDEPLOY_MQTT: True}
    base = "custom_components.openwrt.flows.options_mqtt"
    with (
        patch(f"{base}.async_get_broker_defaults", AsyncMock(return_value=EXTERNAL)),
        patch(
            "custom_components.openwrt.config_flow.create_client",
            MagicMock(return_value=AsyncMock()),
        ),
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_deploy_mqtt_presence",
            AsyncMock(return_value=(False, "FAIL: broker")),
        ),
    ):
        await flow.async_step_options_mqtt_presence(
            {
                CONF_MQTT_PRESENCE: True,
                CONF_MQTT_BROKER: "typo.example",
                CONF_MQTT_PORT: 1884,
                CONF_MQTT_USERNAME: "other",
                CONF_MQTT_PASSWORD: OLD_PASSWORD,
            }
        )
        result = await run_step(flow, flow.async_step_options_do_deploy_mqtt_presence())
        assert result["step_id"] == "options_deploy_failed"
        assert result["description_placeholders"] == {"error": "FAIL: broker"}
        assert "options_mqtt_presence" in result["menu_options"]
        result = await flow.async_step_options_mqtt_presence()
        assert result["step_id"] == "options_mqtt_presence"
        with patch.object(flow, "async_step_options_permissions", AsyncMock()):
            await flow.async_step_options_mqtt_presence(
                {CONF_MQTT_PRESENCE: False, CONF_MQTT_PASSWORD: PASSWORD_UNCHANGED}
            )
    assert {k: flow._options.get(k) for k in saved} == {
        **saved,
        CONF_MQTT_PRESENCE: False,
    }
    assert CONF_MQTT_MANAGED not in flow._options


async def test_options_redeploy_rotates_managed_password(hass, run_step) -> None:
    """Re-deploy renews the password and deploys it; the login stays."""
    flow = _options_flow(hass, MANAGED_OPTIONS)
    flow._options = {**MANAGED_OPTIONS, CONF_REDEPLOY_MQTT: True}
    base = "custom_components.openwrt.flows.options_mqtt"
    deploy = AsyncMock(return_value=(True, None))
    with (
        patch(f"{base}.async_get_broker_defaults", AsyncMock(return_value=MANAGED)),
        patch(f"{base}.async_ensure_broker_user", AsyncMock()) as ensure,
        patch(f"{base}.async_remove_broker_user", AsyncMock()) as remove,
        patch(
            "custom_components.openwrt.config_flow.create_client",
            MagicMock(return_value=AsyncMock()),
        ),
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_deploy_mqtt_presence",
            deploy,
        ),
    ):
        result = await flow.async_step_options_mqtt_presence(
            {
                CONF_MQTT_PRESENCE: True,
                CONF_MQTT_BROKER: "192.0.2.10",
                CONF_MQTT_PORT: 1883,
                CONF_MQTT_USERNAME: "",
                CONF_MQTT_PASSWORD: "",
            }
        )
        assert result["step_id"] == "options_mqtt_zone"
        await run_step(flow, flow.async_step_options_do_deploy_mqtt_presence())
    new_password = flow._options[CONF_MQTT_PASSWORD]
    assert new_password != PASSWORD
    ensure.assert_awaited_once_with(
        hass, USERNAME, new_password, "OpenWrt MQTT presence (kitchen)"
    )
    assert deploy.await_args.args[2]["password"] == new_password
    remove.assert_not_awaited()


async def test_options_disable_revokes_login_before_router_cleanup(
    hass, run_step
) -> None:
    """Disabling deletes the login even when the router can't be cleaned."""
    flow = _options_flow(hass, MANAGED_OPTIONS)
    flow._options = {**MANAGED_OPTIONS, CONF_MQTT_PRESENCE: False}
    base = "custom_components.openwrt.flows.options_mqtt"
    with (
        patch(f"{base}.async_remove_broker_user", AsyncMock()) as remove,
        patch(
            "custom_components.openwrt.config_flow.create_client",
            MagicMock(return_value=AsyncMock()),
        ),
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_remove_mqtt_presence",
            AsyncMock(return_value=(False, "unreachable")),
        ),
    ):
        result = await run_step(flow, flow.async_step_options_do_remove_mqtt_presence())
    assert result["step_id"] == "options_remove_failed"
    assert result["description_placeholders"] == {"error": "unreachable"}
    remove.assert_awaited_once_with(hass, USERNAME)


async def test_options_tracking_off_revokes_managed_login(hass, run_step) -> None:
    """Turning Device Tracking off removes presence, managed login included."""
    flow = _options_flow(hass, {**MANAGED_OPTIONS, "track_devices": True})
    hass.data[DOMAIN]["e"] = {"coordinator": MagicMock(_device_history={})}
    base = "custom_components.openwrt.flows.options_mqtt"
    with (
        patch(f"{base}.async_remove_broker_user", AsyncMock()) as revoke,
        patch(f"{base}.async_ensure_broker_user", AsyncMock()) as ensure,
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_remove_mqtt_presence",
            AsyncMock(return_value=(True, None)),
        ) as cleanup,
        patch(
            "custom_components.openwrt.config_flow.create_client",
            MagicMock(return_value=AsyncMock()),
        ),
        patch(
            "custom_components.openwrt.config_flow.translation.async_get_translations",
            AsyncMock(return_value={}),
        ),
    ):
        await flow.async_step_init({})
        await flow.async_step_options_permissions({"acknowledge": True})
        result = await run_step(
            flow, flow.async_step_options_packages({"track_devices": False})
        )
    assert result["data"][CONF_MQTT_PRESENCE] is False
    revoke.assert_awaited_once_with(hass, USERNAME)
    cleanup.assert_awaited_once()
    ensure.assert_not_awaited()


async def test_reconfigure_failed_deploy_keeps_the_entrys_login(hass, run_step) -> None:
    """A login a saved entry uses survives a failed deploy, with its password."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    owner = _entry(MANAGED_OPTIONS)
    hass.config_entries.async_entries = MagicMock(return_value=[owner])
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {"source": "reconfigure"}
    flow._get_reconfigure_entry = MagicMock(return_value=owner)
    # Reconfigure starts from the entry's options, so it reuses its login.
    flow._data = {
        "host": "192.0.2.1",
        **MANAGED_OPTIONS,
        CONF_MQTT_PASSWORD: OLD_PASSWORD,
    }
    flow._device_info = {"hostname": "router"}
    with (
        patch(
            "custom_components.openwrt.flows.features.async_ensure_broker_user",
            AsyncMock(),
        ),
        patch.object(mqtt_broker, "async_ensure_broker_user", AsyncMock()) as restore,
        patch.object(mqtt_broker, "async_remove_broker_user", AsyncMock()) as remove,
        patch(
            "custom_components.openwrt.config_flow.create_client",
            MagicMock(return_value=AsyncMock()),
        ),
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_deploy_mqtt_presence",
            AsyncMock(return_value=(False, "FAIL: broker")),
        ),
    ):
        result = await run_step(flow, flow.async_step_do_deploy_mqtt_presence())
    assert result["step_id"] == "deploy_failed"
    remove.assert_not_awaited()
    restore.assert_awaited_once_with(
        hass, USERNAME, PASSWORD, "OpenWrt MQTT presence (router)"
    )


async def test_options_failed_deploy_releases_the_new_login(hass, run_step) -> None:
    """A failed switch to a managed login deletes it; a failed renewal undoes it."""
    manual = {CONF_MQTT_PRESENCE: True, CONF_MQTT_MANAGED: False}
    renewed = {**MANAGED_OPTIONS, CONF_MQTT_PASSWORD: OLD_PASSWORD}
    for saved, removed in ((manual, True), (MANAGED_OPTIONS, False)):
        flow = _options_flow(hass, saved)
        hass.config_entries.async_entries = MagicMock(return_value=[flow._config_entry])
        flow._options = dict(renewed)
        with (
            patch(
                "custom_components.openwrt.flows.options_mqtt.async_ensure_broker_user",
                AsyncMock(),
            ),
            patch.object(
                mqtt_broker, "async_ensure_broker_user", AsyncMock()
            ) as restore,
            patch.object(
                mqtt_broker, "async_remove_broker_user", AsyncMock()
            ) as remove,
            patch(
                "custom_components.openwrt.config_flow.create_client",
                MagicMock(return_value=AsyncMock()),
            ),
            patch(
                "custom_components.openwrt.helpers.mqtt_presence.async_deploy_mqtt_presence",
                AsyncMock(return_value=(False, "FAIL: broker")),
            ),
        ):
            result = await run_step(
                flow, flow.async_step_options_do_deploy_mqtt_presence()
            )
        assert result["step_id"] == "options_deploy_failed"
        assert remove.await_count == int(removed)
        if not removed:
            restore.assert_awaited_once_with(
                hass, USERNAME, PASSWORD, "OpenWrt MQTT presence (kitchen)"
            )


async def test_remove_entry_gives_up_on_a_hanging_router() -> None:
    """A router that never answers can't hold up removing the entry."""
    import asyncio

    import custom_components.openwrt as integration

    client = AsyncMock()

    async def hang() -> None:
        await asyncio.sleep(3600)

    client.connect.side_effect = hang
    with (
        patch.object(integration, "REMOVE_ENTRY_ROUTER_TIMEOUT", 0.05),
        patch.object(integration, "async_remove_broker_user", AsyncMock()),
        patch.object(integration, "create_client", MagicMock(return_value=client)),
    ):
        await asyncio.wait_for(
            async_remove_entry(MagicMock(), _entry(MANAGED_OPTIONS)), timeout=2
        )


@pytest.mark.parametrize(
    ("saved", "removed"),
    [
        ({CONF_MQTT_PRESENCE: False}, True),
        ({CONF_MQTT_MANAGED: False, CONF_MQTT_USERNAME: "alice"}, True),
        ({}, False),
    ],
    ids=["presence_off", "manual_login", "same_login"],
)
async def test_reconfigure_removes_a_dropped_managed_login(
    hass, saved: dict, removed: bool
) -> None:
    """Reconfigure deletes the managed login once the router stops using it."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    entry = _entry(MANAGED_OPTIONS)
    entry.data = {"host": "192.0.2.1"}
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {"source": "reconfigure"}
    flow._data = {**entry.data, **MANAGED_OPTIONS, **saved}
    with (
        patch(
            "custom_components.openwrt.config_flow.async_remove_broker_user",
            AsyncMock(),
        ) as remove_login,
        patch.object(flow, "_async_remove_mqtt_presence", AsyncMock()),
        patch.object(flow, "_get_reconfigure_entry", create=True, return_value=entry),
        patch.object(hass.config_entries, "async_update_entry"),
        patch.object(hass.config_entries, "async_reload", AsyncMock()),
    ):
        await flow._create_entry()

    if removed:
        remove_login.assert_awaited_once_with(hass, USERNAME)
    else:
        remove_login.assert_not_awaited()
