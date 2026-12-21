"""Home Assistant device registry mixin for OpenWrt coordinator."""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING, Any

from homeassistant.const import CONF_HOST
from homeassistant.helpers import (
    device_registry as dr,
)

from .. import coordinator
from ..api.base import OpenWrtData
from ..const import (
    ATTR_MANUFACTURER,
    CONF_SKIP_RANDOM_MAC,
    DEFAULT_SKIP_RANDOM_MAC,
    DOMAIN,
)
from ..helpers import (
    _lookup_device,
    format_ap_device_id,
    format_ap_name,
    format_ap_stable_id,
    format_radio_device_id,
    format_radio_name,
    format_subdevice_name,
    normalize_band,
    resolve_router_name,
)
from ..helpers.mac_vendor import get_mac_vendor_info
from .device_registry_cleanup import cleanup_orphaned_devices

if TYPE_CHECKING:
    from .base import CoordinatorBase

    _Base = CoordinatorBase
else:
    _Base = object

_LOGGER = logging.getLogger(__name__)


def _owned_by_entry(device: Any, entry_id: str) -> bool:
    """Return whether a registry device belongs to the given config entry.

    Since HA 2026.9 a device has a single config_entry_id; reading the old
    config_entries set logs a deprecation, so it is only the fallback.
    """
    owner = getattr(device, "config_entry_id", None)
    if owner is not None:
        return bool(owner == entry_id)
    return entry_id in getattr(device, "config_entries", ())


class DeviceRegistryMixin(_Base):
    """Mixin for updating Home Assistant device registry with router, APs, radios and clients."""

    def _async_reparent_connected_devices(
        self,
        data: OpenWrtData,
        device_registry: dr.DeviceRegistry,
    ) -> None:
        """Move existing wireless client devices below their current SSID."""
        get_by_connection = getattr(
            device_registry, "async_get_device_by_connection", None
        )

        for connected in data.connected_devices:
            if (
                not connected.mac
                or not connected.connected
                or not connected.is_wireless
            ):
                continue

            mac = connected.mac.lower()
            client_device = _lookup_device(
                device_registry,
                (DOMAIN, mac),
                self.config_entry.entry_id,
            )
            if client_device is None:
                if get_by_connection is not None:
                    client_device = get_by_connection(
                        (dr.CONNECTION_NETWORK_MAC, mac), self.config_entry.entry_id
                    )
                elif hasattr(device_registry, "async_get_devices"):
                    conns = device_registry.async_get_devices(
                        connections={(dr.CONNECTION_NETWORK_MAC, mac)},
                        config_entry_id=self.config_entry.entry_id,
                    )
                    client_device = conns[0] if conns else None
                elif hasattr(device_registry.devices, "get_entry"):
                    client_device = device_registry.devices.get_entry(
                        connections={(dr.CONNECTION_NETWORK_MAC, mac)},
                        config_entry_id=self.config_entry.entry_id,
                    )
                else:
                    client_device = device_registry.async_get_device(
                        connections={(dr.CONNECTION_NETWORK_MAC, mac)}
                    )
            if client_device is None:
                continue

            parent_identifier = coordinator.get_via_device(
                self.hass,
                self,
                self.config_entry,
                mac,
            )
            parent_device = _lookup_device(
                device_registry,
                parent_identifier,
                self.config_entry.entry_id,
            )
            if (
                parent_device is not None
                and client_device.via_device_id != parent_device.id
            ):
                device_registry.async_update_device(
                    client_device.id,
                    via_device_id=parent_device.id,
                )

    async def _async_update_device_registry(self, data: OpenWrtData) -> None:
        """Update the device registry with fresh device information."""
        if not data.device_info:
            return

        device_info = data.device_info
        device_registry = dr.async_get(self.hass)
        skip_random = self.config_entry.options.get(
            CONF_SKIP_RANDOM_MAC, DEFAULT_SKIP_RANDOM_MAC
        )

        # Identify gateway device for topology mapping
        via_device_id: str | None = None
        if device_info.gateway_mac:
            gw_mac = device_info.gateway_mac.lower()
            if hasattr(device_registry, "async_get_devices"):
                # The gateway is another config entry's device (the upstream
                # router, or another integration's), so search every entry.
                # async_get_device_by_connection only searches the one given.
                # Skip this entry's own devices: a client device it tracks for
                # the gateway's MAC is not the gateway, and would make a loop.
                entry_id = self.config_entry.entry_id
                gw_dev = next(
                    (
                        dev
                        for dev in device_registry.async_get_devices(
                            connections={(dr.CONNECTION_NETWORK_MAC, gw_mac)}
                        )
                        if not _owned_by_entry(dev, entry_id)
                    ),
                    None,
                )
                if gw_dev:
                    via_device_id = gw_dev.id
            else:
                dev_devices = getattr(device_registry, "devices", None)
                devices_iterable = (
                    dev_devices.values()
                    if isinstance(dev_devices, dict)
                    else (dev_devices or ())
                )
                for item in devices_iterable:
                    dev = (
                        device_registry.async_get(item)
                        if isinstance(item, str)
                        else item
                    )
                    if not dev:
                        continue
                    if any(
                        conn[0] == dr.CONNECTION_NETWORK_MAC
                        and conn[1].lower() == gw_mac
                        for conn in dev.connections
                    ):
                        via_device_id = dev.id
                        break

        # Prefer MAC address for router identity to ensure consistency with legacy devices
        if device_info.mac_address:
            mac_id = dr.format_mac(device_info.mac_address)
            if (
                self.router_id != mac_id
                and self.router_id.replace(":", "").lower()
                != mac_id.replace(":", "").lower()
            ):
                _LOGGER.debug(
                    "Updating router identity for registry cleanup",
                )
                self.router_id = mac_id
                # Update config entry unique_id if it's missing or differs from normalized mac_id
                if (
                    not self.config_entry.unique_id
                    or self.config_entry.unique_id != mac_id
                ):
                    self.hass.config_entries.async_update_entry(
                        self.config_entry, unique_id=mac_id
                    )

        _LOGGER.debug(
            "Updating device registry entry for router: model=%s",
            device_info.model,
        )

        # Combine both MAC and IP identifiers to ensure stable device association
        # during migration and consistent lookup.
        identifiers = {(DOMAIN, self.router_id)}
        if self.router_id != self.config_entry.data[CONF_HOST]:
            identifiers.add((DOMAIN, self.config_entry.data[CONF_HOST]))
        # Ensure we always add the original unique_id to prevent duplicate unmapped devices
        if (
            self.config_entry.unique_id
            and self.config_entry.unique_id != self.router_id
        ):
            identifiers.add((DOMAIN, self.config_entry.unique_id))

        # Determine current name to prevent downgrading to less descriptive versions
        current_name = None
        existing_device = next(
            (
                dev
                for ident in identifiers
                if (
                    dev := _lookup_device(
                        device_registry, ident, self.config_entry.entry_id
                    )
                )
                is not None
            ),
            None,
        )

        if existing_device and existing_device.name:
            current_name = existing_device.name

        new_name = resolve_router_name(
            self.config_entry, device_info, current_name=current_name
        )

        router_entry = device_registry.async_get_or_create(
            config_entry_id=self.config_entry.entry_id,
            identifiers=identifiers,
            connections=(
                {(dr.CONNECTION_NETWORK_MAC, device_info.mac_address.lower())}
                if device_info.mac_address
                else None
            ),
            manufacturer=device_info.release_distribution or ATTR_MANUFACTURER,
            model=device_info.model or device_info.board_name,
            name=new_name,
            sw_version=device_info.firmware_version,
            hw_version=device_info.board_name,
            via_device_id=via_device_id,
            configuration_url=f"http://{self.config_entry.data[CONF_HOST]}",
        )
        if (
            self.config_entry.options.get("use_hostname_as_name", False)
            and new_name
            and router_entry.name != new_name
        ):
            device_registry.async_update_device(router_entry.id, name=new_name)

        # 2. Register physical radios and AP devices for wireless interfaces.
        radio_info: dict[str, str] = {}
        for wifi in data.wireless_interfaces:
            if not wifi.radio:
                continue
            band = (
                normalize_band(wifi.band or wifi.frequency)
                if wifi.band or wifi.frequency
                else ""
            )
            radio_info.setdefault(wifi.radio, band)

        for radio, band in radio_info.items():
            label = format_subdevice_name(
                format_radio_name(radio, band), self.config_entry, new_name
            )
            radio_device = device_registry.async_get_or_create_child(
                config_entry_id=self.config_entry.entry_id,
                parent_device_id=router_entry.id,
                identifiers={(DOMAIN, format_radio_device_id(self.router_id, radio))},
                name=label,
            )
            # Preserve user-defined name_by_user while updating generated name.
            if radio_device.name != label:
                device_registry.async_update_device(
                    radio_device.id,
                    name=label,
                )

        # Ensure stable_id is based on SSID and Band to prevent duplicates
        # for mesh routers that spawn multiple virtual interfaces per radio.
        ap_info: dict[str, tuple[str, str]] = {}

        for wifi in data.wireless_interfaces:
            # Skip interfaces without name or SSID
            if not wifi.name or not wifi.ssid:
                continue

            # Use the normalised band string ("2.4 GHz", "5 GHz", "6 GHz") rather
            # than the raw frequency in MHz. This groups all virtual interfaces on
            # the same radio+SSID combination under one stable AP device, even
            # when different channels are reported across updates.
            band = (
                normalize_band(wifi.band or wifi.frequency)
                if wifi.band or wifi.frequency
                else ""
            )
            label = format_subdevice_name(
                format_ap_name(wifi.ssid, band), self.config_entry, new_name
            )

            # Group virtual interfaces only within the same physical radio.
            stable_id = format_ap_stable_id(wifi.ssid, band, wifi.radio)
            self.interface_to_stable_id[wifi.name] = stable_id
            if wifi.section:
                self.interface_to_stable_id[wifi.section] = stable_id
            if wifi.ifname:
                self.interface_to_stable_id[wifi.ifname] = stable_id
            ap_info[stable_id] = (label, wifi.radio)

        for stable_id, (label, _radio) in ap_info.items():
            ssid_device = device_registry.async_get_or_create_child(
                config_entry_id=self.config_entry.entry_id,
                parent_device_id=router_entry.id,
                identifiers={(DOMAIN, format_ap_device_id(self.router_id, stable_id))},
                name=label,
            )
            if ssid_device.name != label:
                device_registry.async_update_device(
                    ssid_device.id,
                    name=label,
                )

        self._async_reparent_connected_devices(data, device_registry)

        # 3. Retroactively update manufacturer/model for already-registered tracked devices.
        # HA only writes manufacturer/model at first creation; subsequent coordinator polls
        # are ignored unless we call async_update_device() explicitly. This loop fixes all
        # devices that were registered before the OUI mapping was added or that were created
        # with the generic "OpenWrt" / "Tracked device" defaults.
        mac_pattern = re.compile(r"^([0-9a-f]{2}:){5}[0-9a-f]{2}$", re.IGNORECASE)
        for dev in dr.async_entries_for_config_entry(
            device_registry, self.config_entry.entry_id
        ):
            # Skip the root router device, child devices, and merged/auxiliary entries
            if (
                dev.via_device_id is None
                or getattr(dev, "parent_device_id", None) is not None
                or dev.disabled_by is not None
                or dev.entry_type is not None
            ):
                continue

            # Only proceed if the device still has placeholder manufacturer/model
            if not (
                dev.manufacturer in (None, "OpenWrt", "by OpenWrt", "manufacturer")
                or dev.model in (None, "Tracked device", "model")
            ):
                continue

            for ident in dev.identifiers:
                if ident[0] != DOMAIN:
                    continue
                ident_str = str(ident[1])
                if not mac_pattern.match(ident_str):
                    continue

                vendor_info = get_mac_vendor_info(ident_str)
                if not vendor_info:
                    break

                new_manufacturer, new_model = vendor_info
                # Only write if the values differ from the current ones
                if dev.manufacturer != new_manufacturer or dev.model != new_model:
                    _LOGGER.debug(
                        "Updating tracked device %s: manufacturer %s -> %s, model %s -> %s",
                        ident_str,
                        dev.manufacturer,
                        new_manufacturer,
                        dev.model,
                        new_model,
                    )
                    device_registry.async_update_device(
                        dev.id,
                        manufacturer=new_manufacturer,
                        model=new_model,
                    )
                break

        # 4. Cleanup orphaned devices
        cleanup_orphaned_devices(
            self,
            device_registry,
            data,
            ap_info,
            radio_info,
            skip_random,
        )
