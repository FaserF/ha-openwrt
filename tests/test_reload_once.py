"""Reconfigure, reauth and the options flow reload the entry once."""

from unittest.mock import AsyncMock, MagicMock, patch

from custom_components.openwrt import async_setup_entry


async def test_setup_adds_no_update_listener(hass) -> None:
    """The flows reload the entry themselves, so setup must not add a listener.

    An update listener that reloads would set the entry up a second time after
    async_update_reload_and_abort, and Home Assistant 2026.12 rejects that
    combination.
    """
    hass.async_add_import_executor_job = AsyncMock()
    hass.config_entries.async_forward_entry_setups = AsyncMock()
    entry = MagicMock(data={"host": "192.0.2.1"}, options={})

    with (
        patch("custom_components.openwrt.create_client", return_value=AsyncMock()),
        patch(
            "custom_components.openwrt.OpenWrtDataCoordinator", return_value=AsyncMock()
        ),
        patch("custom_components.openwrt._async_migrate_entity_units"),
        patch("custom_components.openwrt._async_cleanup_disabled_features"),
    ):
        assert await async_setup_entry(hass, entry)

    entry.add_update_listener.assert_not_called()
