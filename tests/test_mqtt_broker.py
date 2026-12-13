"""Tests for the broker login MQTT presence creates and manages itself."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import probatio
import pytest
from homeassistant.auth.providers import homeassistant as auth_ha
from homeassistant.helpers import config_validation as cv

from custom_components.openwrt import _async_repair_broker_user, async_remove_entry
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
    mqtt_presence_options,
    mqtt_presence_schema,
)
from custom_components.openwrt.helpers import mqtt_broker
from custom_components.openwrt.helpers.mqtt_broker import (
    BrokerDefaults,
    async_ensure_broker_user,
    async_get_broker_defaults,
    async_remove_broker_user,
)

MANAGED = BrokerDefaults(broker="192.0.2.10", port=1883, managed=True)
# Random per run: no password literal for secret scanners to flag.
USERNAME = "openwrt-r"
PASSWORD = mqtt_broker.generate_broker_password()
OLD_PASSWORD = mqtt_broker.generate_broker_password()
EXTERNAL = BrokerDefaults(broker="broker.example", port=1883, managed=False)


def _hass_with_mqtt(broker: str | None, hassio: bool = True) -> MagicMock:
    hass = MagicMock()
    hass.config.components = {"hassio", "mqtt"} if hassio else {"mqtt"}
    entries = [] if broker is None else [MagicMock(data={"broker": broker})]
    hass.config_entries.async_entries = MagicMock(return_value=entries)
    return hass


@pytest.mark.parametrize(
    ("broker", "hassio", "expected"),
    [
        (None, True, None),
        # Mosquitto app: the router gets HA's address, and HA manages the login.
        ("core-mosquitto", True, BrokerDefaults("192.0.2.10", 1883, True)),
        # Same name outside a Supervisor install is just some host.
        ("core-mosquitto", False, BrokerDefaults("core-mosquitto", 1883, False)),
        ("localhost", False, BrokerDefaults("192.0.2.10", 1883, False)),
        ("127.0.0.1", False, BrokerDefaults("192.0.2.10", 1883, False)),
        ("broker.example", True, BrokerDefaults("broker.example", 1883, False)),
    ],
)
async def test_broker_defaults(broker, hassio, expected) -> None:
    """Translate HA's MQTT entry into what the router should use."""
    hass = _hass_with_mqtt(broker, hassio)
    with patch.object(
        mqtt_broker.network,
        "async_get_source_ip",
        AsyncMock(return_value="192.0.2.10"),
    ) as source_ip:
        assert await async_get_broker_defaults(hass, "192.0.2.1") == expected
    if expected and expected.broker == "192.0.2.10":
        source_ip.assert_awaited_once_with(hass, "192.0.2.1")


async def test_broker_defaults_resolves_router_hostname() -> None:
    """A router given by name is resolved off the event loop first."""
    hass = _hass_with_mqtt("core-mosquitto")
    hass.async_add_executor_job = AsyncMock(return_value="192.0.2.1")
    with patch.object(
        mqtt_broker.network,
        "async_get_source_ip",
        AsyncMock(return_value="192.0.2.10"),
    ) as source_ip:
        await async_get_broker_defaults(hass, "router.lan")
    source_ip.assert_awaited_once_with(hass, "192.0.2.1")


def test_options_manual_login_is_kept() -> None:
    """A typed username always wins, even when HA could manage one."""
    form = {
        CONF_MQTT_PRESENCE: True,
        CONF_MQTT_USERNAME: "me",
        CONF_MQTT_PASSWORD: PASSWORD,
    }
    assert mqtt_presence_options(form, {}, MANAGED, "router") == {
        **form,
        CONF_MQTT_MANAGED: False,
    }


def test_options_empty_login_without_managed_broker_stays_anonymous() -> None:
    """Nothing is generated for a broker HA can't administer."""
    form = {CONF_MQTT_USERNAME: "", CONF_MQTT_PASSWORD: ""}
    options = mqtt_presence_options(form, {}, EXTERNAL, "router")
    assert options[CONF_MQTT_MANAGED] is False
    assert options[CONF_MQTT_USERNAME] == ""


def test_options_empty_login_generates_one_per_router() -> None:
    """Each router gets its own recognisable login with a strong password."""
    form = {CONF_MQTT_USERNAME: "", CONF_MQTT_PASSWORD: ""}
    a = mqtt_presence_options(form, {}, MANAGED, "Living Room AP")
    b = mqtt_presence_options(form, {}, MANAGED, "Living Room AP")
    assert a[CONF_MQTT_MANAGED] is True
    assert a[CONF_MQTT_USERNAME].startswith("openwrt-living-room-ap-")
    assert a[CONF_MQTT_USERNAME] != b[CONF_MQTT_USERNAME]
    assert len(a[CONF_MQTT_PASSWORD]) >= 32


def test_options_managed_login_is_reused_or_rotated() -> None:
    """Reconfiguring keeps the login; a redeploy renews only the password."""
    current = {
        CONF_MQTT_MANAGED: True,
        CONF_MQTT_USERNAME: "openwrt-r-0001",
        CONF_MQTT_PASSWORD: OLD_PASSWORD,
    }
    form = {CONF_MQTT_USERNAME: "", CONF_MQTT_PASSWORD: ""}
    kept = mqtt_presence_options(form, current, MANAGED, "r")
    assert kept[CONF_MQTT_USERNAME] == "openwrt-r-0001"
    assert kept[CONF_MQTT_PASSWORD] == OLD_PASSWORD
    rotated = mqtt_presence_options(form, current, MANAGED, "r", rotate=True)
    assert rotated[CONF_MQTT_USERNAME] == "openwrt-r-0001"
    assert rotated[CONF_MQTT_PASSWORD] not in (OLD_PASSWORD, "")


def _form(current: dict) -> dict:
    """Serialize the MQTT presence form the way the REST API does."""
    serialized = probatio.to_field_list(
        mqtt_presence_schema(current, EXTERNAL, enabled=True),
        custom_serializer=cv.custom_serializer,
    )
    return {field["name"]: field for field in serialized}


def test_form_never_sends_the_stored_password() -> None:
    """A manual login shows its username and a placeholder, never the password."""
    form = _form({CONF_MQTT_USERNAME: "me", CONF_MQTT_PASSWORD: PASSWORD})
    assert PASSWORD not in json.dumps(form)
    assert form[CONF_MQTT_USERNAME]["description"]["suggested_value"] == "me"
    password = form[CONF_MQTT_PASSWORD]["description"]["suggested_value"]
    assert password == PASSWORD_UNCHANGED
    # A managed login shows as empty fields, as before.
    form = _form({CONF_MQTT_MANAGED: True, CONF_MQTT_USERNAME: USERNAME})
    assert form[CONF_MQTT_USERNAME]["description"]["suggested_value"] is None
    assert form[CONF_MQTT_PASSWORD]["description"]["suggested_value"] is None


@pytest.mark.parametrize(
    ("submitted", "stored"),
    [
        ({CONF_MQTT_USERNAME: "me", CONF_MQTT_PASSWORD: PASSWORD_UNCHANGED}, PASSWORD),
        ({CONF_MQTT_USERNAME: "me", CONF_MQTT_PASSWORD: OLD_PASSWORD}, OLD_PASSWORD),
        # The frontend leaves cleared fields out.
        ({CONF_MQTT_USERNAME: "me"}, ""),
        ({}, ""),
        # Clearing only the username drops the password too.
        ({CONF_MQTT_PASSWORD: PASSWORD_UNCHANGED}, ""),
    ],
)
def test_options_password_placeholder(submitted: dict, stored: str) -> None:
    """The placeholder keeps the stored password; anything else replaces it."""
    current = {CONF_MQTT_USERNAME: "me", CONF_MQTT_PASSWORD: PASSWORD}
    options = mqtt_presence_options(submitted, current, EXTERNAL, "r")
    assert options[CONF_MQTT_USERNAME] == submitted.get(CONF_MQTT_USERNAME, "")
    assert options[CONF_MQTT_PASSWORD] == stored
    assert options[CONF_MQTT_MANAGED] is False


def test_options_cleared_manual_login_becomes_managed() -> None:
    """Clearing a manual login hands it to Home Assistant when it can manage it."""
    current = {CONF_MQTT_USERNAME: "me", CONF_MQTT_PASSWORD: PASSWORD}
    options = mqtt_presence_options({}, current, MANAGED, "r")
    assert options[CONF_MQTT_MANAGED] is True
    assert options[CONF_MQTT_USERNAME].startswith("openwrt-r-")
    assert options[CONF_MQTT_PASSWORD] not in (PASSWORD, PASSWORD_UNCHANGED)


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


async def test_ensure_creates_user_without_rights() -> None:
    """A new login gets a local-only user with no groups."""
    hass, provider, patcher = _auth()
    with patcher:
        await async_ensure_broker_user(hass, USERNAME, PASSWORD, "OpenWrt (r)")
    hass.auth.async_create_user.assert_awaited_once_with(
        "OpenWrt (r)", group_ids=[], local_only=True
    )
    provider.async_add_auth.assert_awaited_once_with(USERNAME, PASSWORD)
    hass.auth.async_link_user.assert_awaited_once()


async def test_ensure_repairs_changed_password() -> None:
    """A password changed behind the integration's back is set back."""
    user = MagicMock()
    hass, provider, patcher = _auth(user=user, exists=True)
    with patcher:
        await async_ensure_broker_user(hass, USERNAME, PASSWORD, "OpenWrt (r)")
    hass.auth.async_create_user.assert_not_awaited()
    provider.async_change_password.assert_awaited_once_with(USERNAME, PASSWORD)


async def test_ensure_leaves_valid_login_alone() -> None:
    """Startup with an intact login writes nothing."""
    hass, provider, patcher = _auth(user=MagicMock(), valid=True)
    with patcher:
        await async_ensure_broker_user(hass, USERNAME, PASSWORD, "OpenWrt (r)")
    provider.async_add_auth.assert_not_awaited()
    provider.async_change_password.assert_not_awaited()


async def test_remove_deletes_user_or_orphan_login() -> None:
    """Removing deletes the user, or the bare login if the user is gone."""
    user = MagicMock()
    hass, provider, patcher = _auth(user=user)
    with patcher:
        await async_remove_broker_user(hass, USERNAME)
    hass.auth.async_remove_user.assert_awaited_once_with(user)

    hass, provider, patcher = _auth(user=None)
    with patcher:
        await async_remove_broker_user(hass, USERNAME)  # InvalidUser swallowed
    provider.async_remove_auth.assert_awaited_once_with(USERNAME)


def _entry(options):
    entry = MagicMock()
    entry.title = "router"
    entry.options = options
    return entry


MANAGED_OPTIONS = {
    CONF_MQTT_PRESENCE: True,
    CONF_MQTT_MANAGED: True,
    CONF_MQTT_USERNAME: USERNAME,
    CONF_MQTT_PASSWORD: PASSWORD,
}


async def test_setup_repairs_and_removal_deletes_managed_login() -> None:
    """Setup recreates the managed login; removing the entry deletes it."""
    hass = MagicMock()
    client = AsyncMock()
    with (
        patch(
            "custom_components.openwrt.async_ensure_broker_user", AsyncMock()
        ) as ensure,
        patch(
            "custom_components.openwrt.async_remove_broker_user", AsyncMock()
        ) as remove,
        patch(
            "custom_components.openwrt.create_client", MagicMock(return_value=client)
        ),
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_remove_mqtt_presence",
            AsyncMock(side_effect=OSError("router offline")),
        ) as cleanup,
    ):
        await _async_repair_broker_user(hass, _entry(MANAGED_OPTIONS))
        ensure.assert_awaited_once_with(
            hass, USERNAME, PASSWORD, "OpenWrt MQTT presence (router)"
        )
        # An offline router doesn't stop the removal.
        await async_remove_entry(hass, _entry(MANAGED_OPTIONS))
        remove.assert_awaited_once_with(hass, USERNAME)
        cleanup.assert_awaited_once_with(client)
        client.disconnect.assert_awaited_once()

        ensure.reset_mock()
        remove.reset_mock()
        cleanup.reset_mock()
        manual = {**MANAGED_OPTIONS, CONF_MQTT_MANAGED: False}
        await _async_repair_broker_user(hass, _entry(manual))
        await async_remove_entry(hass, _entry(manual))
        ensure.assert_not_awaited()
        remove.assert_not_awaited()
        cleanup.assert_awaited_once()  # a manual login's scripts are removed too

        cleanup.reset_mock()
        await async_remove_entry(hass, _entry({}))
        cleanup.assert_not_awaited()


async def test_config_flow_creates_login_and_removes_it_on_failure(
    hass, run_step
) -> None:
    """The flow creates the login before deploying and drops it if that fails."""
    from custom_components.openwrt.api.base import OpenWrtPermissions
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow._data = {"host": "192.0.2.1"}
    flow._device_info = {"hostname": "kitchen"}
    flow._permissions = OpenWrtPermissions(write_mqtt=True)
    base = "custom_components.openwrt.flows.features"
    with (
        patch(f"{base}.async_get_broker_defaults", AsyncMock(return_value=MANAGED)),
        patch(f"{base}.async_ensure_broker_user", AsyncMock()) as ensure,
        patch.object(mqtt_broker, "async_remove_broker_user", AsyncMock()) as remove,
        patch(
            "custom_components.openwrt.config_flow.create_client",
            MagicMock(return_value=AsyncMock()),
        ),
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_deploy_mqtt_presence",
            AsyncMock(side_effect=[(False, "FAIL: broker"), (True, None)]),
        ),
    ):
        hass.config_entries.async_entries = MagicMock(return_value=[])
        form = await flow.async_step_mqtt_presence()
        schema = form["data_schema"].schema
        fields = {str(k): k for k in schema}
        assert fields[CONF_MQTT_BROKER].default() == "192.0.2.10"
        assert fields[CONF_MQTT_USERNAME].description == {"suggested_value": None}

        result = await flow.async_step_mqtt_presence(
            {
                CONF_MQTT_PRESENCE: True,
                CONF_MQTT_BROKER: "192.0.2.10",
                CONF_MQTT_PORT: 1883,
                CONF_MQTT_USERNAME: "",
                CONF_MQTT_PASSWORD: "",
            }
        )
        assert result["step_id"] == "mqtt_zone"
        username = flow._data[CONF_MQTT_USERNAME]
        assert username.startswith("openwrt-kitchen-")

        result = await run_step(
            flow, flow.async_step_mqtt_zone({"mqtt_zone": "zone.home"})
        )
        assert result["step_id"] == "deploy_failed"
        assert result["description_placeholders"] == {"error": "FAIL: broker"}
        ensure.assert_awaited_once()
        remove.assert_awaited_once_with(hass, username)

        with patch.object(flow, "_create_entry", AsyncMock(return_value="done")):
            assert (
                await run_step(flow, flow.async_step_do_deploy_mqtt_presence())
                == "done"
            )
        assert ensure.await_count == 2
        assert remove.await_count == 1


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


async def test_options_switch_to_manual_removes_managed_login(hass, run_step) -> None:
    """Typing a login replaces the managed one, which is then deleted."""
    flow = _options_flow(hass, MANAGED_OPTIONS)
    flow._options = {
        CONF_MQTT_PRESENCE: True,
        CONF_MQTT_MANAGED: False,
        CONF_MQTT_USERNAME: "me",
        CONF_MQTT_PASSWORD: PASSWORD,
    }
    base = "custom_components.openwrt.flows.options_mqtt"
    with (
        patch(f"{base}.async_ensure_broker_user", AsyncMock()) as ensure,
        patch(f"{base}.async_remove_broker_user", AsyncMock()) as remove,
        patch(
            "custom_components.openwrt.config_flow.create_client",
            MagicMock(return_value=AsyncMock()),
        ),
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_deploy_mqtt_presence",
            AsyncMock(return_value=(True, None)),
        ),
    ):
        result = await run_step(flow, flow.async_step_options_do_deploy_mqtt_presence())
    assert result["type"] == "CREATE_ENTRY"
    ensure.assert_not_awaited()
    remove.assert_awaited_once_with(hass, USERNAME)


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


async def test_release_deletes_a_login_stored_with_presence_off() -> None:
    """A failed deploy can't revive the stored login of an entry with presence off."""
    hass = MagicMock()
    owner = _entry({**MANAGED_OPTIONS, CONF_MQTT_PRESENCE: False})
    hass.config_entries.async_entries = MagicMock(return_value=[owner])
    with (
        patch.object(mqtt_broker, "async_ensure_broker_user", AsyncMock()) as ensure,
        patch.object(mqtt_broker, "async_remove_broker_user", AsyncMock()) as remove,
    ):
        await mqtt_broker.async_release_broker_user(hass, USERNAME)
    ensure.assert_not_awaited()
    remove.assert_awaited_once_with(hass, USERNAME)


@pytest.mark.parametrize(
    ("source", "saved"),
    [("user", {}), ("reconfigure", MANAGED_OPTIONS)],
    ids=["setup", "reconfigure"],
)
async def test_presence_off_saves_the_saved_login_not_the_failed_one(
    hass, source: str, saved: dict
) -> None:
    """Unticking presence after a failed deploy keeps the entry's own login."""
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow

    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {"source": source}
    flow._get_reconfigure_entry = MagicMock(return_value=_entry(saved))
    # Left by the failed deploy of a new managed login.
    flow._data = {
        "host": "192.0.2.1",
        CONF_MQTT_PRESENCE: True,
        CONF_MQTT_BROKER: "192.0.2.10",
        CONF_MQTT_MANAGED: True,
        CONF_MQTT_USERNAME: "openwrt-new",
        CONF_MQTT_PASSWORD: OLD_PASSWORD,
    }
    with (
        patch(
            "custom_components.openwrt.flows.features.async_get_broker_defaults",
            AsyncMock(return_value=MANAGED),
        ),
        patch.object(flow, "_create_entry", AsyncMock()) as create,
    ):
        await flow.async_step_mqtt_presence({CONF_MQTT_PRESENCE: False})
    create.assert_awaited_once()
    login = {
        k: flow._data[k]
        for k in (
            CONF_MQTT_BROKER,
            CONF_MQTT_MANAGED,
            CONF_MQTT_USERNAME,
            CONF_MQTT_PASSWORD,
        )
        if k in flow._data
    }
    assert login == {k: v for k, v in saved.items() if k != CONF_MQTT_PRESENCE}
    assert flow._data[CONF_MQTT_PRESENCE] is False


async def test_options_deployment_saves_the_options_itself(hass) -> None:
    """A closed dialog never resumes the flow, so the shielded work saves them."""
    flow = _options_flow(hass, MANAGED_OPTIONS)
    flow._options = dict(MANAGED_OPTIONS, **{CONF_MQTT_PASSWORD: OLD_PASSWORD})
    hass.config_entries.async_update_entry = MagicMock(return_value=True)
    hass.config_entries.async_schedule_reload = MagicMock()
    base = "custom_components.openwrt.flows.options_mqtt"
    with (
        patch(f"{base}.async_ensure_broker_user", AsyncMock()),
        patch(
            "custom_components.openwrt.config_flow.create_client",
            MagicMock(return_value=AsyncMock()),
        ),
        patch(
            "custom_components.openwrt.helpers.mqtt_presence.async_deploy_mqtt_presence",
            AsyncMock(return_value=(True, None)),
        ),
    ):
        await flow._async_deploy_mqtt_presence()

    hass.config_entries.async_update_entry.assert_called_once_with(
        flow._config_entry, options=flow._options
    )
    # The flow's own save finds nothing changed, so it would not reload
    hass.config_entries.async_schedule_reload.assert_called_once_with(
        flow._config_entry.entry_id
    )
