"""Repairs that older versions raised on a failed login are deleted."""

from unittest.mock import MagicMock, patch

from custom_components.openwrt import async_setup


async def test_old_auth_repairs_deleted(hass) -> None:
    """Every entry's leftover auth repair and orphaned entry repairs go."""
    entry1 = MagicMock(entry_id="entry1")
    hass.config_entries.async_entries.return_value = [entry1]
    registry = MagicMock()
    registry.issues = {
        ("openwrt", "auth_failed_entry1"): None,
        ("openwrt", "auth_failed_removed"): None,
        ("openwrt", "missing_packages_entry1"): None,
        ("openwrt", "stale_permissions_removed"): None,
        ("other", "auth_failed_x"): None,
    }
    with patch("custom_components.openwrt.repairs.ir") as ir:
        ir.async_get.return_value = registry
        assert await async_setup(hass, {})

    deleted = [call.args[1:] for call in ir.async_delete_issue.call_args_list]
    assert deleted == [
        ("openwrt", "auth_failed_entry1"),
        ("openwrt", "auth_failed_removed"),
        ("openwrt", "stale_permissions_removed"),
    ]
