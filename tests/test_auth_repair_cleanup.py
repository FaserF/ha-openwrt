"""Repairs that older versions raised on a failed login are deleted."""

from unittest.mock import MagicMock, patch

from custom_components.openwrt import async_setup


async def test_old_auth_repairs_deleted(hass) -> None:
    """Every entry's leftover auth repair goes, including removed entries'."""
    registry = MagicMock()
    registry.issues = {
        ("openwrt", "auth_failed_entry1"): None,
        ("openwrt", "auth_failed_removed"): None,
        ("openwrt", "missing_packages_entry1"): None,
        ("other", "auth_failed_x"): None,
    }
    with patch("custom_components.openwrt.ir") as ir:
        ir.async_get.return_value = registry
        assert await async_setup(hass, {})

    deleted = [call.args[1:] for call in ir.async_delete_issue.call_args_list]
    assert deleted == [
        ("openwrt", "auth_failed_entry1"),
        ("openwrt", "auth_failed_removed"),
    ]
