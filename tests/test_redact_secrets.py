"""Secrets in entry data and options must not reach logs or diagnostics."""

import json
import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.redact import async_redact_data
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openwrt.config_flow import OpenWrtConfigFlow, OpenWrtOptionsFlow
from custom_components.openwrt.const import (
    CONF_MQTT_PASSWORD,
    CONF_PASSWORD,
    CONF_SSH_KEY,
    DATA_COORDINATOR,
    DOMAIN,
)
from custom_components.openwrt.diagnostics import async_get_config_entry_diagnostics

# Listed by hand so a key dropped from SECRET_KEYS fails here.
SECRETS = {
    CONF_PASSWORD: "router-password-1f3c",
    CONF_SSH_KEY: "-----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1rZXktdjE\n",
    CONF_MQTT_PASSWORD: "broker-password-9a7e",
}
ENTRY_DATA = {
    "host": "192.0.2.1",
    "username": "root",
    "connection_type": "ssh",
    "mqtt_username": "openwrt",
    **SECRETS,
}


def _assert_no_secret(text: str) -> None:
    for key, value in SECRETS.items():
        for line in value.splitlines():
            assert line not in text, f"{key} leaked"


async def test_connection_test_log_redacts_secrets(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """The connection test's debug log masks every secret."""
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    caplog.set_level(logging.DEBUG, logger="custom_components.openwrt")

    client = MagicMock(
        connect=AsyncMock(side_effect=Exception("boom")),
        disconnect=AsyncMock(),
        perform_diagnostics=AsyncMock(return_value={}),
    )
    with patch(
        "custom_components.openwrt.config_flow.create_client", return_value=client
    ):
        await flow._test_connection(dict(ENTRY_DATA))

    assert "Starting connection test" in caplog.text
    assert "'mqtt_username': 'openwrt'" in caplog.text  # the rest stays readable
    _assert_no_secret(caplog.text)


async def test_options_log_redacts_secrets(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """The options flow's debug log masks every secret."""
    entry = MagicMock(options={}, data=ENTRY_DATA, entry_id="entry")
    flow = OpenWrtOptionsFlow(entry)
    flow.hass = hass
    flow.async_step_options_permissions = AsyncMock(return_value={})
    caplog.set_level(logging.DEBUG, logger="custom_components.openwrt")

    await flow.async_step_init(dict(SECRETS))

    assert "Options init submitted" in caplog.text
    _assert_no_secret(caplog.text)


async def test_diagnostics_redact_secrets(hass: HomeAssistant) -> None:
    """Diagnostics mask every secret in entry data and options."""
    entry = MockConfigEntry(
        domain=DOMAIN, data=ENTRY_DATA, options={**SECRETS, "mqtt_broker": "192.0.2.2"}
    )
    entry.add_to_hass(hass)
    coordinator = MagicMock(data=None, last_update_success=True)
    hass.data[DOMAIN] = {entry.entry_id: {DATA_COORDINATOR: coordinator}}

    # conftest mocks homeassistant.components.diagnostics; use the real helper.
    with patch(
        "custom_components.openwrt.diagnostics.async_redact_data", async_redact_data
    ):
        diag = await async_get_config_entry_diagnostics(hass, entry)

    for key in SECRETS:
        assert diag["config_entry"][key] == "**REDACTED**"
        assert diag["options"][key] == "**REDACTED**"
    assert diag["options"]["mqtt_broker"] == "**REDACTED**"
    assert diag["config_entry"]["mqtt_username"] == "openwrt"
    _assert_no_secret(json.dumps(diag))
    assert "192.0.2.2" not in json.dumps(diag)
