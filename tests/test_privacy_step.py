"""A new entry is only created after the data processing notice is accepted."""

from unittest.mock import patch

import pytest
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME

from custom_components.openwrt.config_flow import OpenWrtConfigFlow
from custom_components.openwrt.config_flow_base import BaseConfigFlow
from custom_components.openwrt.const import CONF_CONNECTION_TYPE, CONNECTION_TYPE_UBUS


@pytest.fixture
def flow(hass, monkeypatch) -> OpenWrtConfigFlow:
    """A flow that has everything it needs to create the entry."""
    monkeypatch.setattr(BaseConfigFlow, "PRIVACY_STEP_ENABLED", True)
    monkeypatch.setattr(BaseConfigFlow, "PRIVACY_MODE", "required")
    flow = OpenWrtConfigFlow()
    flow.hass = hass
    flow.context = {"source": "user"}
    flow._data = {
        CONF_HOST: "192.0.2.1",
        CONF_USERNAME: "root",
        CONF_PASSWORD: "password",
        CONF_CONNECTION_TYPE: CONNECTION_TYPE_UBUS,
    }
    flow._device_info = {"hostname": "MyRouter", "mac_address": "AA:BB:CC:DD:EE:FF"}
    return flow


async def test_notice_comes_before_the_entry(flow) -> None:
    """Finishing the setup shows the notice and creates nothing yet."""
    with patch.object(flow, "async_create_entry") as create:
        result = await flow._create_entry()

    assert result["step_id"] == "privacy"
    create.assert_not_called()


async def test_declining_the_notice_creates_nothing(flow) -> None:
    """The user stays on the notice, with an error, until they accept."""
    with patch.object(flow, "async_create_entry") as create:
        await flow._create_entry()
        result = await flow.async_step_privacy({"privacy_accepted": False})

    assert result["step_id"] == "privacy"
    assert result["errors"] == {"base": "privacy_required"}
    create.assert_not_called()


async def test_accepting_the_notice_creates_the_entry(flow) -> None:
    """Accepting creates the entry with the data and title the setup collected."""
    with patch.object(flow, "async_create_entry") as create:
        await flow._create_entry()
        await flow.async_step_privacy({"privacy_accepted": True})

    kwargs = create.call_args.kwargs
    assert kwargs["title"] == "MyRouter"
    assert kwargs["data"][CONF_HOST] == "192.0.2.1"
