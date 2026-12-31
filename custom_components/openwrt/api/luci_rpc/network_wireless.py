# mypy: disable-error-code="attr-defined,has-type"
"""LuCI RPC wireless networking mixin for OpenWrt."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import shlex

from ..base import WirelessInterface
from .network_wireless_control import LuciRpcWirelessControlMixin

_LOGGER = logging.getLogger(__name__)


class LuciRpcNetworkWirelessMixin(LuciRpcWirelessControlMixin):
    """Mixin for LuCI RPC wireless networking operations."""

    async def get_wireless_interfaces(self) -> list[WirelessInterface]:
        """Get wireless interfaces via ubus iwinfo and UCI."""
        interfaces: list[WirelessInterface] = []
        iface_names: set[str] = set()
        reloading = False

        # 1. Primary source: network.wireless status (UCI state)
        if self.packages.wireless is not False:
            try:
                wireless_data = await self.execute_command(
                    "ubus call network.wireless status 2>/dev/null"
                )
                if wireless_data and wireless_data.strip().startswith("{"):
                    data = json.loads(wireless_data)
                    # While netifd reconfigures a radio, its status gives no
                    # ifname, or the next one, for BSSes hostapd still runs.
                    reloading = any(
                        isinstance(radio_data, dict) and radio_data.get("pending")
                        for radio_data in data.values()
                    )
                    for radio_name, radio_data in data.items():
                        if not isinstance(radio_data, dict):
                            continue
                        for iface in radio_data.get("interfaces", []):
                            # Prefer the actual kernel interface name (ifname/device)
                            # over the UCI section name. On devices like the Velop WHW03
                            # that use phy*-ap* naming, the section field (e.g.
                            # "default_radio0") differs from the actual device name
                            # (e.g. "phy0-ap0"). Using section as the primary name
                            # prevents the iwinfo step from recognising the real device
                            # name as "already seen", causing duplicate entries.
                            section = iface.get("section", "")
                            ifname = iface.get("ifname") or iface.get("device", "")
                            # Use the actual kernel name if available; fall back to
                            # the UCI section name only when no kernel name exists.
                            iface_name = ifname or section
                            if not iface_name:
                                continue

                            iface_config = iface.get("config", {})
                            iface_disabled = WirelessInterface._uci_disabled(
                                iface_config.get("disabled", False)
                            )
                            wifi = WirelessInterface(
                                name=iface_name,
                                ssid=iface_config.get("ssid", ""),
                                mode=iface_config.get("mode", ""),
                                encryption=iface_config.get("encryption", ""),
                                enabled=not radio_data.get("disabled", False),
                                interface_enabled=not iface_disabled,
                                up=radio_data.get("up", False),
                                radio=radio_name,
                                radio_enabled=not radio_data.get("disabled", False),
                                htmode=radio_data.get("config", {}).get("htmode", ""),
                                hwmode=radio_data.get("config", {}).get("hwmode", ""),
                                section=section,
                                ifname=ifname,
                            )
                            interfaces.append(wifi)
                            # Track both the kernel name and the UCI section name so
                            # the iwinfo step does not create a second entry for the
                            # same physical interface under a different name.
                            iface_names.add(iface_name)
                            if section and section != iface_name:
                                iface_names.add(section)
                            if ifname and ifname != iface_name:
                                iface_names.add(ifname)
            except Exception as err:
                _LOGGER.debug("network.wireless status failed via LuCI: %s", err)

        # network.wireless omits its interface list when a physical radio is
        # disabled. Always supplement the runtime response with UCI so the
        # configured radio and SSID entities remain present and can be turned
        # back on from Home Assistant.
        if self.packages.wireless is not False:
            try:
                uci_wireless_str = await self.execute_command("uci export wireless")
                if uci_wireless_str:
                    sections: dict[str, dict[str, str]] = {}
                    current_section = ""
                    for line in uci_wireless_str.splitlines():
                        line = line.strip()
                        if line.startswith("config"):
                            parts = line.split()
                            if len(parts) >= 3:
                                current_section = parts[2].strip("'\"")
                                sections[current_section] = {".type": parts[1]}
                        elif line.startswith("option") and current_section:
                            parts = line.split(None, 2)
                            if len(parts) >= 3:
                                sections[current_section][parts[1]] = parts[2].strip(
                                    "'\""
                                )

                    by_section = {
                        wifi.section: wifi for wifi in interfaces if wifi.section
                    }
                    for sect_name, sect_data in sections.items():
                        if sect_data.get(".type") != "wifi-iface":
                            continue

                        radio_name = sect_data.get("device", "")
                        radio_config = sections.get(radio_name, {})
                        radio_disabled = WirelessInterface._uci_disabled(
                            radio_config.get("disabled", "0")
                        )
                        iface_disabled = WirelessInterface._uci_disabled(
                            sect_data.get("disabled", "0")
                        )
                        configured_enabled = not (radio_disabled or iface_disabled)

                        existing = by_section.get(sect_name)
                        if existing is not None:
                            existing.radio = existing.radio or radio_name
                            existing.radio_enabled = not radio_disabled
                            existing.interface_enabled = not iface_disabled
                            existing.enabled = configured_enabled
                            existing.up = existing.up and configured_enabled
                            existing.ssid = existing.ssid or sect_data.get("ssid", "")
                            existing.mode = existing.mode or sect_data.get("mode", "")
                            existing.encryption = existing.encryption or sect_data.get(
                                "encryption", ""
                            )
                            existing.hwmode = existing.hwmode or radio_config.get(
                                "hwmode", ""
                            )
                            existing.band = (
                                existing.band
                                or WirelessInterface._band_from_raw(
                                    radio_config.get("band", "")
                                    or radio_config.get("hwmode", "")
                                )
                            )
                            continue

                        iface_name = sect_data.get("ifname") or sect_name
                        wifi = WirelessInterface(
                            name=iface_name,
                            ssid=sect_data.get("ssid", ""),
                            mode=sect_data.get("mode", ""),
                            encryption=sect_data.get("encryption", ""),
                            enabled=configured_enabled,
                            interface_enabled=not iface_disabled,
                            up=configured_enabled,
                            radio=radio_name,
                            radio_enabled=not radio_disabled,
                            htmode=radio_config.get("htmode", ""),
                            hwmode=radio_config.get("hwmode", ""),
                            section=sect_name,
                            ifname=sect_data.get("ifname", ""),
                            band=WirelessInterface._band_from_raw(
                                radio_config.get("band", "")
                                or radio_config.get("hwmode", "")
                            ),
                        )
                        interfaces.append(wifi)
                        by_section[sect_name] = wifi
                        iface_names.add(iface_name)
            except Exception as err:
                _LOGGER.debug("UCI wireless supplement failed via LuCI: %s", err)

        # 2. Supplement/Fallback: iwinfo devices
        iw_devs = set()
        if self.packages.wireless is not False:
            try:
                iw_devs_str = await self.execute_command(
                    "ubus call iwinfo devices 2>/dev/null"
                )
                if iw_devs_str and iw_devs_str.strip().startswith("{"):
                    iw_devs = set(json.loads(iw_devs_str).get("devices", []))
                # BSSes netifd never lists (e.g. OWE transition) were there on
                # the last poll; keep them through a reload.
                previous = getattr(self.coordinator, "data", None)
                known = (
                    {w.name for w in previous.wireless_interfaces if not w.section}
                    if previous
                    else set()
                )
                for name in iw_devs:
                    if name not in iface_names and (not reloading or name in known):
                        wifi = WirelessInterface(name=name, enabled=True, up=True)
                        interfaces.append(wifi)
                        iface_names.add(name)
            except Exception as err:
                _LOGGER.debug("get_wireless_interfaces failed: %s", err or type(err).__name__)

        # 3. Populate metrics via ubus iwinfo info in parallel
        async def _fetch_metrics(wifi: WirelessInterface) -> None:
            iface_name = wifi.name
            # Only call iwinfo if the device is known to iwinfo or looks like a wireless device
            if iface_name not in iw_devs and not iface_name.startswith(
                ("wlan", "ath", "ra", "wl", "phy", "ap", "radio")
            ):
                return

            try:
                # Get basic info
                iwinfo_str = await self.execute_command(
                    f"ubus call iwinfo info {shlex.quote(json.dumps({'device': iface_name}, separators=(',', ':')))} 2>/dev/null"
                )
                if iwinfo_str and iwinfo_str.strip().startswith("{"):
                    info = json.loads(iwinfo_str)
                    if not wifi.ssid:
                        wifi.ssid = info.get("ssid", "")
                    wifi.mac_address = info.get("bssid", "").upper()
                    wifi.channel = info.get("channel", 0)
                    wifi.frequency = str(info.get("frequency", ""))
                    wifi.signal = info.get("signal", 0)
                    wifi.noise = info.get("noise", 0)
                    wifi.bitrate = (
                        (info.get("bitrate", 0) / 1000.0)
                        if info.get("bitrate")
                        else 0.0
                    )

                    # Quality
                    q_val = info.get("quality")
                    q_max = info.get("quality_max", 100)
                    if q_val is not None and q_max:
                        wifi.quality = round((q_val / q_max) * 100, 1)

                    if info.get("txpower") is not None:
                        wifi.txpower = info["txpower"]
                    if info.get("txpower_offset") is not None:
                        wifi.txpower_offset = info["txpower_offset"]
                    wifi.apply_iwinfo_modes(info)

                    # Association list for client count
                    assoc_str = await self.execute_command(
                        f"ubus call iwinfo assoclist {shlex.quote(json.dumps({'device': iface_name}, separators=(',', ':')))} 2>/dev/null"
                    )
                    if assoc_str and assoc_str.strip().startswith("{"):
                        assoc = json.loads(assoc_str).get("results", [])
                        wifi.clients_count = len(assoc)

                    if not wifi.clients_count:
                        with contextlib.suppress(Exception):
                            clients_str = await self.execute_command(
                                f"ubus call {shlex.quote(f'hostapd.{iface_name}')} get_clients 2>/dev/null"
                            )
                            if clients_str and clients_str.strip().startswith("{"):
                                hc = json.loads(clients_str).get("clients", {})
                                wifi.clients_count = len(hc)
            except Exception as err:
                _LOGGER.debug("Failed to get iwinfo for %s: %s", iface_name, err)
                if (
                    self.coordinator
                    and self.coordinator.data
                    and self.coordinator.data.wireless_interfaces
                ):
                    for prev_wifi in self.coordinator.data.wireless_interfaces:
                        if prev_wifi.name == wifi.name:
                            wifi.ssid = prev_wifi.ssid
                            wifi.mac_address = prev_wifi.mac_address
                            wifi.channel = prev_wifi.channel
                            wifi.frequency = prev_wifi.frequency
                            wifi.signal = prev_wifi.signal
                            wifi.noise = prev_wifi.noise
                            wifi.bitrate = prev_wifi.bitrate
                            wifi.quality = prev_wifi.quality
                            wifi.hwmode = prev_wifi.hwmode
                            wifi.encryption = prev_wifi.encryption
                            wifi.clients_count = prev_wifi.clients_count
                            wifi.enabled = prev_wifi.enabled
                            wifi.up = prev_wifi.up
                            wifi.radio = wifi.radio or prev_wifi.radio
                            wifi.htmode = wifi.htmode or prev_wifi.htmode
                            wifi.txpower = wifi.txpower or prev_wifi.txpower
                            wifi.txpower_offset = (
                                wifi.txpower_offset or prev_wifi.txpower_offset
                            )
                            wifi.mesh_id = wifi.mesh_id or prev_wifi.mesh_id
                            wifi.mesh_fwding = wifi.mesh_fwding or prev_wifi.mesh_fwding
                            wifi.ifname = wifi.ifname or prev_wifi.ifname
                            wifi.section = wifi.section or prev_wifi.section
                            wifi.band = wifi.band or prev_wifi.band
                            wifi.width = wifi.width or prev_wifi.width
                            wifi.standard = wifi.standard or prev_wifi.standard
                            break

        if interfaces:
            await asyncio.gather(*[_fetch_metrics(w) for w in interfaces])

        # 4. Deduplicate and clean up
        # We group by Section ID (UCI), MAC address, or SSID+Frequency
        unique_ifaces: list[WirelessInterface] = []
        seen_keys: set[str] = set()

        for wifi in interfaces:
            # Skip interfaces that are clearly not operational or redundant placeholders
            # (No MAC and no SSID usually means a disabled/misconfigured UCI section)
            if (
                not wifi.mac_address
                and not wifi.ssid
                and wifi.mode.lower() in ("", "ap", "master")
            ):
                _LOGGER.debug(
                    "Skipping non-operational wireless interface: %s", wifi.name
                )
                continue

            # Skip unconfigured generic placeholders (ghosts)
            is_ghost_name = any(
                (wifi.name or "").startswith(p) or (wifi.section or "").startswith(p)
                for p in ["default_radio", "wifinet", "radio"]
            )
            if is_ghost_name and (
                not wifi.ssid
                or (wifi.ssid == "OpenWrt" and not wifi.mac_address)
                or wifi.mac_address == "00:00:00:00:00:00"
            ):
                _LOGGER.debug(
                    "Skipping ghost wireless interface: %s (SSID: %s)",
                    wifi.name,
                    wifi.ssid,
                )
                continue

            # Create a key for deduplication
            # Priority 1: MAC address (BSSID)
            # Priority 2: SSID + Radio (for merging UCI sections with physical interfaces)
            # Priority 3: Section ID (UCI)
            # Priority 4: SSID + Frequency
            if wifi.mac_address:
                key = f"mac_{wifi.mac_address.lower()}"
            elif wifi.ssid and wifi.radio:
                key = f"ssid_radio_{wifi.ssid}_{wifi.radio}"
            elif wifi.section:
                key = f"section_{wifi.section}"
            elif wifi.ssid and wifi.frequency:
                key = f"ssid_freq_{wifi.ssid}_{wifi.frequency}"
            else:
                key = f"name_{wifi.name}"

            if key not in seen_keys:
                unique_ifaces.append(wifi)
                seen_keys.add(key)
            else:
                # Merge data if this one has more info
                existing = next(
                    i
                    for i in unique_ifaces
                    if (
                        (wifi.mac_address and i.mac_address == wifi.mac_address)
                        or (wifi.section and i.section == wifi.section)
                        or (
                            wifi.ssid
                            and wifi.frequency
                            and i.ssid == wifi.ssid
                            and i.frequency == wifi.frequency
                        )
                    )
                )
                # Prefer system name over UCI section name for existing.name
                if len(wifi.name) > len(existing.name) and not existing.mac_address:
                    existing.name = wifi.name

                if not existing.frequency and wifi.frequency:
                    existing.frequency = wifi.frequency
                if not existing.mac_address and wifi.mac_address:
                    existing.mac_address = wifi.mac_address
                if not existing.ssid and wifi.ssid:
                    existing.ssid = wifi.ssid
                existing.clients_count = wifi.clients_count
                if wifi.ifname and not existing.ifname:
                    existing.ifname = wifi.ifname

        return unique_ifaces
