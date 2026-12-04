"""Setup adds no update listener, so the flows reload the entry once."""

from unittest.mock import AsyncMock, MagicMock, patch

from custom_components.openwrt import async_setup_entry


async def test_setup_adds_no_update_listener(hass) -> None:
    """The flows reload the entry themselves.

    An update listener would reload it a second time after
    async_update_reload_and_abort, and OptionsFlowWithReload raises ValueError
    when the entry has one.
    """
    hass.config_entries.async_forward_entry_setups = AsyncMock()
    entry = MagicMock(data={"host": "192.0.2.1"}, options={})

    with patch("custom_components.openwrt.create_client", return_value=AsyncMock()):
        assert await async_setup_entry(hass, entry)

    entry.add_update_listener.assert_not_called()
