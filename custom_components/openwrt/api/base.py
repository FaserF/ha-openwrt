"""Base client interface for OpenWrt API communication."""

from __future__ import annotations

import abc
import logging
import shlex
from typing import TYPE_CHECKING, Any

import aiohttp

from .base_defaults import OpenWrtClientDefaultsMixin, OpenWrtCommandError
from .client import (
    OpenWrtAggregatorMixin,
    OpenWrtClientHelpersMixin,
    OpenWrtMeshMixin,
    OpenWrtStatusMixin,
)
from .models import (
    AccessControl,
    AdBlockStatus,
    BanIpStatus,
    BatmanGateway,
    BatmanNeighbor,
    BatmanOriginator,
    ConnectedDevice,
    DeviceInfo,
    DhcpLease,
    DiagnosticResult,
    FirewallRedirect,
    FirewallRule,
    IpNeighbor,
    LatencyResult,
    LedInfo,
    LldpNeighbor,
    MwanPolicy,
    MwanPolicyInterface,
    MwanStatus,
    NetworkInterface,
    NlbwmonTraffic,
    OpenWrtData,
    OpenWrtPackages,
    OpenWrtPermissions,
    ProcessInfo,
    QModemInfo,
    ServiceInfo,
    SimpleAdBlockStatus,
    SqmStatus,
    StorageUsage,
    SystemResources,
    TailscalePeer,
    TailscaleStatus,
    UpnpMapping,
    UsbDevice,
    VpnInterface,
    WifiCredentials,
    WireGuardInterface,
    WireGuardPeer,
    WirelessInterface,
    WpsStatus,
    classify_service,
    parse_mwan_track_metrics,
)
from .provisioning import PROVISION_SCRIPT_TEMPLATE

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)

# A reachable router accepts a TCP connection within milliseconds and finishes a
# TLS handshake well within a second, however slow it is to answer, so a login
# stops waiting for an unreachable one after this.
CONNECT_TIMEOUT = 5
# aiohttp's default (5 minutes in total, 30 s to connect) with that connect time.
LOGIN_TIMEOUT = aiohttp.ClientTimeout(total=5 * 60, sock_connect=CONNECT_TIMEOUT)

__all__ = [
    "AccessControl",
    "AdBlockStatus",
    "BanIpStatus",
    "BatmanGateway",
    "BatmanNeighbor",
    "BatmanOriginator",
    "ConnectedDevice",
    "DeviceInfo",
    "DhcpLease",
    "DiagnosticResult",
    "FirewallRedirect",
    "FirewallRule",
    "IpNeighbor",
    "LatencyResult",
    "LedInfo",
    "LldpNeighbor",
    "MwanPolicy",
    "MwanPolicyInterface",
    "MwanStatus",
    "NetworkInterface",
    "NlbwmonTraffic",
    "OpenWrtClient",
    "OpenWrtCommandError",
    "OpenWrtData",
    "OpenWrtPackages",
    "OpenWrtPermissions",
    "PROVISION_SCRIPT_TEMPLATE",
    "ProcessInfo",
    "QModemInfo",
    "ServiceInfo",
    "SimpleAdBlockStatus",
    "SqmStatus",
    "StorageUsage",
    "SystemResources",
    "TailscalePeer",
    "TailscaleStatus",
    "UpnpMapping",
    "UsbDevice",
    "VpnInterface",
    "WifiCredentials",
    "WireGuardInterface",
    "WireGuardPeer",
    "WirelessInterface",
    "WpsStatus",
    "classify_service",
    "parse_mwan_track_metrics",
]


class OpenWrtClient(
    OpenWrtClientDefaultsMixin,
    OpenWrtAggregatorMixin,
    OpenWrtStatusMixin,
    OpenWrtMeshMixin,
    OpenWrtClientHelpersMixin,
    abc.ABC,
):
    """Abstract base class for OpenWrt API clients."""

    def __init__(
        self,
        hass: HomeAssistant,
        session: aiohttp.ClientSession | None,
        host: str,
        username: str,
        password: str,
        port: int = 80,
        use_ssl: bool = False,
        verify_ssl: bool = False,
        dhcp_software: str = "auto",
        trust_stale_arp: bool = True,
        trust_bridge_fdb: bool = True,
    ) -> None:
        """Initialize the client."""
        self.hass = hass
        self.session = session
        self.host = host
        self.username = username
        self.password = password
        self.port = port
        self.use_ssl = use_ssl
        self.verify_ssl = verify_ssl
        self.dhcp_software = dhcp_software
        self.trust_stale_arp = trust_stale_arp
        self.trust_bridge_fdb = trust_bridge_fdb
        self._connected = False
        self._poll_count = 0
        self._cached_device_info: DeviceInfo | None = None
        self._cached_slow_data: dict[str, Any] = {}
        self._last_cpu_stats: tuple[int, int] | None = None
        self._logread_flag: str | None = None
        self.packages = OpenWrtPackages()
        self.coordinator: Any = None
        self._last_connect_error: Exception | None = None
        self._last_slow_poll_time = 0.0
        # Bumped by every invalidation, so one that lands while a slow poll
        # is in flight survives that poll's timestamp update.
        self._slow_poll_generation = 0
        self._last_medium_poll_time = 0.0
        self._cached_medium_data: dict[str, Any] = {}

    def _invalidate_slow_poll(self) -> None:
        """Make the next poll re-read the slow tier, e.g. after a router action."""
        self._last_slow_poll_time = 0.0
        self._slow_poll_generation += 1

    @property
    def connected(self) -> bool:
        """Return whether the client is connected."""
        return self._connected

    @abc.abstractmethod
    async def connect(self) -> bool:
        """Establish connection and authenticate."""
        raise NotImplementedError

    @abc.abstractmethod
    async def disconnect(self) -> None:
        """Disconnect from the device."""
        raise NotImplementedError

    @abc.abstractmethod
    async def get_device_info(self) -> DeviceInfo:
        """Get device information."""
        raise NotImplementedError

    @abc.abstractmethod
    async def get_system_resources(self) -> SystemResources:
        """Get system resource usage."""
        raise NotImplementedError

    @abc.abstractmethod
    async def check_permissions(self) -> OpenWrtPermissions:
        """Check what permissions the current user has."""
        raise NotImplementedError

    @abc.abstractmethod
    async def check_packages(self) -> OpenWrtPackages:
        """Check installed packages."""
        raise NotImplementedError

    async def user_exists(self, username: str) -> bool:
        """Check if a system user exists on the device."""
        # Try checking via /etc/passwd first as it's often more accessible
        try:
            # We use cat via execute_command, but subclasses might override this
            # to use a more direct file-read if available (e.g. ubus file.read)
            passwd = await self.execute_command("cat /etc/passwd 2>/dev/null")
            if passwd and f"{username}:" in passwd:
                return True
        except Exception as err:
            _LOGGER.debug("user_exists failed: %s", err or type(err).__name__)

        # Fallback to id -u
        try:
            output = await self.execute_command(
                f"id -u {shlex.quote(username)} 2>/dev/null"
            )
            return output.strip().isdigit()
        except Exception:
            return False

    @abc.abstractmethod
    async def provision_user(
        self,
        username: str,
        password: str,
    ) -> tuple[bool, str | None]:
        """Create a dedicated system user and configure RPC permissions.

        Returns:
            (success, error_message)
        """
        raise NotImplementedError

    @abc.abstractmethod
    async def get_wireless_interfaces(self) -> list[WirelessInterface]:
        """Get wireless interface information."""
        raise NotImplementedError

    async def get_lldp_neighbors(self) -> list[LldpNeighbor]:
        """Get LLDP neighbor information."""
        return []

    @abc.abstractmethod
    async def get_nlbwmon_data(self) -> dict[str, NlbwmonTraffic]:
        """Get bandwidth usage per MAC from nlbwmon."""

    @abc.abstractmethod
    async def get_wifi_credentials(self) -> list[WifiCredentials]:
        """Get Wi-Fi credentials for QR code generation."""

    @abc.abstractmethod
    async def get_local_macs(self) -> set[str]:
        """Get all MAC addresses belonging to the router's physical and virtual interfaces."""
        raise NotImplementedError

    @abc.abstractmethod
    async def get_local_ips(self) -> set[str]:
        """Get all IP addresses belonging to the router."""
        raise NotImplementedError

    @abc.abstractmethod
    async def get_upnp_mappings(self) -> list[UpnpMapping]:
        """Get active UPnP/NAT-PMP port mappings."""
        raise NotImplementedError

    @abc.abstractmethod
    async def get_wireguard_interfaces(self) -> list[WireGuardInterface]:
        """Get WireGuard VPN interface and peer information."""
        raise NotImplementedError

    @abc.abstractmethod
    async def get_network_interfaces(self) -> list[NetworkInterface]:
        """Get network interface information."""
        raise NotImplementedError

    @abc.abstractmethod
    async def get_connected_devices(self) -> list[ConnectedDevice]:
        """Get list of connected clients/devices."""
        raise NotImplementedError

    async def get_neighbors(self) -> list[dict[str, str]]:
        """Get neighbor (ARP/NDP) table entries."""
        return []

    @abc.abstractmethod
    async def get_dhcp_leases(self) -> list[DhcpLease]:
        """Get DHCP lease information."""
        raise NotImplementedError

    async def get_dnsmasq_lease_configs(self) -> list[tuple[str, str | None]]:
        """Get dnsmasq lease files and domains from UCI config."""
        return [("/tmp/dhcp.leases", None)]

    async def get_ip_neighbors(self) -> list[IpNeighbor]:
        """Get IP neighbor (ARP/NDP) table."""
        neighbors: list[IpNeighbor] = []

        # 1. Try ip neigh show
        await self._get_neighbors_ip_neigh(neighbors)

        # 2. Fallback to /proc/net/arp
        if not neighbors:
            await self._get_neighbors_proc_arp(neighbors)

        return neighbors

    async def _get_neighbors_ip_neigh(self, neighbors: list[IpNeighbor]) -> None:
        """Fetch neighbors using 'ip neigh show'."""
        try:
            content = await self.execute_command("ip neigh show 2>/dev/null")
            if content:
                for line in content.strip().split("\n"):
                    neigh = self._parse_ip_neigh_line(line)
                    if neigh:
                        neighbors.append(neigh)
        except Exception as err:
            _LOGGER.debug("_get_neighbors_ip_neigh failed: %s", err or type(err).__name__)

    @abc.abstractmethod
    async def reboot(self) -> bool:
        """Reboot the device."""
        raise NotImplementedError

    @abc.abstractmethod
    async def execute_command(self, command: str) -> str:
        """Execute a command on the device."""
        raise NotImplementedError

    async def file_exec(
        self, command: str, params: list[str] | None = None
    ) -> dict[str, Any]:
        """Execute a binary via rpcd file.exec. Returns {} if unsupported by this client."""
        return {}

    async def read_file(self, path: str) -> str | None:
        """Read a file's contents. None if unsupported by this client or on error."""
        return None

    @abc.abstractmethod
    async def get_firewall_rules(self) -> list[FirewallRule]:
        """Get firewall rules."""
        raise NotImplementedError

    @abc.abstractmethod
    async def set_firewall_rule_enabled(self, section_id: str, enabled: bool) -> bool:
        """Enable or disable a firewall rule."""
        raise NotImplementedError

    @abc.abstractmethod
    async def set_sqm_config(self, section_id: str, **kwargs: Any) -> bool:
        """Set SQM configuration and reload."""
        raise NotImplementedError

    @abc.abstractmethod
    async def install_firmware(
        self,
        url: str,
        keep_settings: bool = True,
        force: bool = False,
        sha256: str = "",
    ) -> None:
        """Install firmware from the given URL, verifying sha256 when given."""
        raise NotImplementedError

    @abc.abstractmethod
    async def get_installed_packages(self) -> list[str]:
        """Get a list of installed packages on the device."""
        raise NotImplementedError

    @abc.abstractmethod
    async def perform_diagnostics(
        self, results: list[DiagnosticResult] | None = None
    ) -> list[DiagnosticResult]:
        """Perform a suite of diagnostic checks to identify configuration issues.

        Each finished check is appended to ``results``, so a caller that stops
        waiting keeps the checks done so far.
        """
        raise NotImplementedError

    @abc.abstractmethod
    async def download_file(self, remote_path: str, local_path: str) -> bool:
        """Download a file from the router to a local path."""
        raise NotImplementedError
