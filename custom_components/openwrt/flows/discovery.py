# mypy: disable-error-code="attr-defined,has-type,assignment"
from __future__ import annotations

import asyncio
import ipaddress
import logging
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse

import voluptuous as vol
from homeassistant.components import network
from homeassistant.config_entries import (
    ConfigFlowResult,
)
from homeassistant.const import CONF_HOST
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
from homeassistant.helpers.service_info.ssdp import SsdpServiceInfo
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
from homeassistant.util.network import is_private

from ..const import (
    CONF_CONNECTION_TYPE,
    CONNECTION_TYPE_LUCI_RPC,
    CONNECTION_TYPE_MAP,
    CONNECTION_TYPE_SSH,
    CONNECTION_TYPE_UBUS,
    DATA_COORDINATOR,
    DOCS_URL,
    DOMAIN,
)
from .discovery_probe import DiscoveryProbeMixin
from .helpers import selector
from .progress import NextStep

if TYPE_CHECKING:
    from ..api.models.data import OpenWrtData

_LOGGER = logging.getLogger(__name__)

# Limit how many hosts known to configured routers are probed in one scan, so
# the scan stays quick on large networks.
MAX_KNOWN_HOSTS_TO_PROBE = 100

# Reverse DNS lookups block a thread of Home Assistant's shared executor (64
# threads). When DNS does not answer, 100 lookups at once filled all of them for
# 5 s, so cap them at half the executor.
MAX_CONCURRENT_REVERSE_DNS = 32


def _is_private_ipv4(value: str) -> bool:
    """Return True for LAN IPv4 addresses (skips IPv6, loopback, WAN and junk)."""
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    # ipaddress' is_private also accepts loopback, link-local and reserved
    # ranges; HA's helper only accepts 10/8, 172.16/12 and 192.168/16
    return address.version == 4 and is_private(address)


def _router_rank(router: Mapping[str, Any]) -> tuple[Any, ...]:
    """Sort key putting the likeliest OpenWrt router first.

    More capabilities first, since each one is a separate probe that matched.
    Then ubus, the most OpenWrt-specific probe, then a resolved hostname, then
    IP order, so the list is the same on every scan.
    """
    capabilities = router.get("capabilities", [])
    host = router["host"]
    try:
        address: tuple[int, Any] = (0, ipaddress.ip_address(host).packed)
    except ValueError:
        address = (1, host)
    return (
        -len(capabilities),
        CONNECTION_TYPE_UBUS not in capabilities,
        router.get("hostname", host) == host,
        address,
    )


class DiscoveryFlowMixin(DiscoveryProbeMixin):
    """Discovery and initial setup steps for OpenWrtConfigFlow."""

    async def async_step_user(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Handle the initial step."""
        if user_input is not None:
            if user_input.get("flow_type") == "manual":
                return await self.async_step_manual_entry()
            return await self.async_step_discovery()

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        "flow_type",
                        default="manual",
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=["discovery", "manual"],
                            translation_key="flow_type",
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        ),
                    ),
                },
            ),
            description_placeholders={"docs_url": DOCS_URL},
        )

    async def async_step_discovery(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Scan for routers in the background."""
        return await self._async_progress("discovery", self._async_discover)

    async def _async_discover(self) -> NextStep:
        """Scan for routers and pick the step that follows."""
        potential_hosts = await self._async_get_potential_hosts()
        tasks = [self._async_probe_router(host) for host in potential_hosts]
        results = await asyncio.gather(*tasks)

        existing_hosts = self._configured_hosts()

        for router_info in results:
            if router_info:
                host = router_info["host"]
                # Skip already configured routers or duplicates
                if host not in existing_hosts and not any(
                    r["host"] == host for r in self._discovered_routers
                ):
                    self._discovered_routers.append(router_info)

        self._discovered_routers.sort(key=_router_rank)

        if not self._discovered_routers:
            return self.async_step_manual_entry
        if len(self._discovered_routers) == 1:
            return self.async_step_confirm_discovery
        return self.async_step_select_device

    def _configured_routers_data(self) -> list[OpenWrtData]:
        """Return the coordinator data of the configured routers that have it."""
        domain_data = self.hass.data.get(DOMAIN, {})
        router_data = []
        for entry in self.hass.config_entries.async_entries(DOMAIN):
            coordinator = domain_data.get(entry.entry_id, {}).get(DATA_COORDINATOR)
            if coordinator and coordinator.data:
                router_data.append(coordinator.data)
        return router_data

    def _configured_hosts(self) -> set[str | None]:
        """Return configured routers' hosts and the IPs they report as their own.

        The IPs catch a router that was configured by hostname.
        """
        hosts = {
            entry.data.get(CONF_HOST)
            for entry in self.hass.config_entries.async_entries(DOMAIN)
        }
        for data in self._configured_routers_data():
            hosts.update(data.local_ips)
        return hosts

    async def _async_get_potential_hosts(self) -> set[str]:
        """Gather potential router IPs from defaults, HA adapters and known hosts."""
        potential_hosts: set[str] = {"192.168.1.1", "192.168.0.1", "10.0.0.1"}

        # Guess the first and last usable host of each network HA is on, the
        # usual gateway addresses. Only the interfaces enabled in Settings >
        # Network (by default the one with the default route) count, which
        # leaves out Docker and other container bridges. The prefix comes from
        # the adapter, as core's network.async_get_ipv4_broadcast_addresses does.
        for adapter in await network.async_get_adapters(self.hass):
            if not adapter["enabled"]:
                continue
            for ipv4 in adapter["ipv4"]:
                interface = ipaddress.IPv4Interface(
                    f"{ipv4['address']}/{ipv4['network_prefix']}"
                )
                net = interface.network
                # /31 and /32 are point-to-point links or host routes, not a LAN.
                if (
                    interface.is_loopback
                    or interface.is_link_local
                    or net.prefixlen > 30
                ):
                    continue
                potential_hosts.update(
                    {str(net[1]), str(net[-2])} - {str(interface.ip)}
                )

        # Other OpenWrt devices (e.g. access points) may only be known to an
        # already-configured router, through its DHCP leases or neighbours.
        # all_connected_devices is included because, unlike dhcp_leases, it is
        # not cut down to the devices picked for device tracking.
        configured_hosts = self._configured_hosts()
        known_hosts: list[str] = []
        for data in self._configured_routers_data():
            for item in (
                *data.dhcp_leases,
                *data.ip_neighbors,
                *data.all_connected_devices,
            ):
                if (
                    item.ip not in configured_hosts
                    and item.ip not in potential_hosts
                    and _is_private_ipv4(item.ip)
                ):
                    known_hosts.append(item.ip)

        known_hosts = list(dict.fromkeys(known_hosts))
        if len(known_hosts) > MAX_KNOWN_HOSTS_TO_PROBE:
            _LOGGER.debug(
                "Probing only the first %s of %s hosts known to configured routers",
                MAX_KNOWN_HOSTS_TO_PROBE,
                len(known_hosts),
            )
        potential_hosts.update(known_hosts[:MAX_KNOWN_HOSTS_TO_PROBE])

        return potential_hosts

    async def async_step_manual_entry(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Handle manual entry if discovery fails or if chosen."""
        if user_input is not None:
            self._data.update(user_input)
            if user_input[CONF_CONNECTION_TYPE] == CONNECTION_TYPE_SSH:
                return await self.async_step_ssh()
            return await self.async_step_credentials()

        return self.async_show_form(
            step_id="manual_entry",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_HOST,
                        default=self._data.get(CONF_HOST, "192.168.1.1"),
                    ): str,
                    vol.Required(
                        CONF_CONNECTION_TYPE,
                        default=self._data.get(
                            CONF_CONNECTION_TYPE, CONNECTION_TYPE_LUCI_RPC
                        ),
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=list(CONNECTION_TYPE_MAP),
                            translation_key="connection_type",
                        ),
                    ),
                },
            ),
        )

    async def async_step_select_device(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Handle selecting a router when multiple are found."""
        if user_input is not None:
            host = user_input["device"]
            if host == "manual":
                return await self.async_step_manual_entry()

            router = next(r for r in self._discovered_routers if r["host"] == host)
            self._discovered_routers = [router]
            self._discovered_name = router.get("hostname")
            return await self.async_step_confirm_discovery()

        # Routers keep their own labels; "manual" is translated
        device_options = [
            {
                "value": r["host"],
                "label": f"{r.get('hostname', 'OpenWrt')} ({r['host']}) - {r['method'].upper()} [Available: {', '.join(r['capabilities'])}]",
            }
            for r in self._discovered_routers
        ]
        device_options.append({"value": "manual", "label": "manual"})

        return self.async_show_form(
            step_id="select_device",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        "device", default=self._discovered_routers[0]["host"]
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=device_options,
                            translation_key="device",
                            mode=selector.SelectSelectorMode.LIST,
                        ),
                    ),
                },
            ),
        )

    async def async_step_ssdp(
        self,
        discovery_info: SsdpServiceInfo,
    ) -> ConfigFlowResult:
        """Handle SSDP auto-discovery."""
        host = (
            urlparse(discovery_info.ssdp_location or "").hostname
            or discovery_info.ssdp_location
        )
        if not host:
            return self.async_abort(reason="no_host")
        self._async_abort_entries_match({CONF_HOST: host})

        # SSDP often includes a serial number which is often the MAC
        serial = discovery_info.upnp.get("serialNumber")
        if serial:
            # Serial is often the MAC or contains it
            unique_id = (
                dr.format_mac(serial) if ":" in serial or len(serial) == 12 else serial
            )
            await self.async_set_unique_id(unique_id)
            self._abort_if_unique_id_configured(
                updates=self._host_update(unique_id, host)
            )
        else:
            await self.async_set_unique_id(host)
            self._abort_if_unique_id_configured()

        hostname = discovery_info.upnp.get("friendlyName") or discovery_info.upnp.get(
            "modelName",
        )
        if self._is_excluded(host, hostname, discovery_info.upnp):
            return self.async_abort(reason="not_openwrt")

        probe_result = await self._async_probe_router(host, hostname)
        if not probe_result:
            return self.async_abort(reason="not_openwrt")

        self._discovered_routers = [probe_result]
        self._discovered_name = probe_result.get("hostname") or f"OpenWrt ({host})"

        self.context["title_placeholders"] = {
            "name": self._discovered_name,
            "host": host,
        }

        return await self.async_step_confirm_discovery()

    async def async_step_dhcp(
        self,
        discovery_info: DhcpServiceInfo,
    ) -> ConfigFlowResult:
        """Handle DHCP auto-discovery."""
        host = discovery_info.ip
        mac = discovery_info.macaddress
        self._async_abort_entries_match({CONF_HOST: host})
        unique_id = dr.format_mac(mac)
        await self.async_set_unique_id(unique_id)
        self._abort_if_unique_id_configured(updates=self._host_update(unique_id, host))

        probe_result = await self._async_probe_router(host, discovery_info.hostname)
        if not probe_result:
            return self.async_abort(reason="not_openwrt")

        self._discovered_routers = [probe_result]
        self._discovered_name = probe_result.get("hostname") or f"OpenWrt ({host})"

        self.context.update(
            {
                "title_placeholders": {
                    "name": self._discovered_name,
                    "host": host,
                },
            },
        )

        return await self.async_step_confirm_discovery()

    async def async_step_zeroconf(
        self,
        discovery_info: ZeroconfServiceInfo,
    ) -> ConfigFlowResult:
        """Handle Zeroconf auto-discovery."""
        host = discovery_info.host
        # Zeroconf properties might have MAC
        mac = discovery_info.properties.get("mac")
        if mac:
            unique_id = dr.format_mac(mac)
            await self.async_set_unique_id(unique_id)
            self._abort_if_unique_id_configured(
                updates=self._host_update(unique_id, host)
            )
        else:
            await self.async_set_unique_id(host)
            self._abort_if_unique_id_configured()

        if self._is_excluded(host, discovery_info.name, discovery_info.properties):
            return self.async_abort(reason="not_openwrt")

        probe_result = await self._async_probe_router(host, discovery_info.name)
        if not probe_result:
            return self.async_abort(reason="not_openwrt")

        self._discovered_routers = [probe_result]
        self._discovered_name = probe_result.get("hostname") or f"OpenWrt ({host})"

        self.context.update(
            {
                "title_placeholders": {
                    "name": self._discovered_name,
                    "host": host,
                },
            },
        )

        return await self.async_step_confirm_discovery()

    async def async_step_confirm_discovery(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Confirm the discovered device."""
        if user_input is not None:
            if user_input.get(CONF_CONNECTION_TYPE) == "manual":
                return await self.async_step_manual_entry()

            router = self._discovered_routers[-1]
            self._data[CONF_HOST] = router["host"]
            self._data[CONF_CONNECTION_TYPE] = user_input.get(
                CONF_CONNECTION_TYPE,
                router["method"],
            )
            return await self.async_step_credentials()

        router = self._discovered_routers[-1]
        capabilities = ", ".join(
            [CONNECTION_TYPE_MAP.get(c, c) for c in router.get("capabilities", [])],
        )

        schema = vol.Schema({})
        options: list[str] = list(router.get("capabilities", []))
        if "manual" not in options:
            options.append("manual")

        if len(options) > 0:
            schema = vol.Schema(
                {
                    vol.Required(
                        CONF_CONNECTION_TYPE,
                        default=router["method"],
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=options,
                            translation_key="connection_type",
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        ),
                    ),
                },
            )

        return self.async_show_form(
            step_id="confirm_discovery",
            data_schema=schema,
            description_placeholders={
                "name": self._discovered_name or "OpenWrt Router",
                "host": router["host"],
                "method": CONNECTION_TYPE_MAP.get(router["method"], router["method"]),
                "capabilities": capabilities,
            },
        )
