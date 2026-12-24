"""Constants for the OpenWrt integration."""

from __future__ import annotations

from typing import Final

from homeassistant.const import Platform

DOMAIN: Final = "openwrt"
DOCS_URL: Final = "https://github.com/FaserF/ha-openwrt"

CONF_HOST: Final = "host"
CONF_USERNAME: Final = "username"
CONF_PASSWORD: Final = "password"
CONF_PORT: Final = "port"
CONF_USE_SSL: Final = "use_ssl"
CONF_VERIFY_SSL: Final = "verify_ssl"
CONF_CONNECTION_TYPE: Final = "connection_type"
CONF_SSH_KEY: Final = "ssh_key"
CONF_UBUS_PATH: Final = "ubus_path"
CONF_API_TOKEN: Final = "api_token"
CONF_UAPI_PATH: Final = "uapi_path"
CONF_UPDATE_INTERVAL: Final = "update_interval"
CONF_CONSIDER_HOME: Final = "consider_home"
CONF_TRACK_DEVICES: Final = "track_devices"
CONF_TRACKED_DEVICES: Final = "tracked_devices"
CONF_MANUAL_TRACKED_DEVICES: Final = "manual_tracked_devices"
CONF_TRACK_WIRED: Final = "track_wired"
CONF_INTERFACE: Final = "interface"
CONF_SKIP_RANDOM_MAC: Final = "skip_random_mac"
CONF_MQTT_PRESENCE: Final = "mqtt_presence"
CONF_MQTT_BROKER: Final = "mqtt_broker"
CONF_MQTT_PORT: Final = "mqtt_port"
CONF_MQTT_USERNAME: Final = "mqtt_username"
CONF_MQTT_PASSWORD: Final = "mqtt_password"
CONF_MQTT_ZONE: Final = "mqtt_zone"
# True when the broker login is a Home Assistant user this integration manages.
CONF_MQTT_MANAGED: Final = "mqtt_managed"
CONF_REDEPLOY_MQTT: Final = "redeploy_mqtt"
CONF_TRUST_STALE_ARP: Final = "trust_stale_arp"
CONF_TRUST_BRIDGE_FDB: Final = "trust_bridge_fdb"
CONF_FORCE_WIRELESS_MACS: Final = "force_wireless_macs"
CONF_REDEPLOY_USER: Final = "redeploy_user"
CONF_REVERSE_DNS: Final = "reverse_dns"
CONF_USE_HOSTNAME_AS_NAME: Final = "use_hostname_as_name"

# Entry data and options keys whose values must never reach logs or diagnostics.
SECRET_KEYS: Final = frozenset(
    {CONF_PASSWORD, CONF_SSH_KEY, CONF_MQTT_PASSWORD, CONF_API_TOKEN}
)

CONF_GPS_MODEM_ENABLED: Final = "gps_modem_enabled"
CONF_GPS_MODEM_PORT: Final = "gps_modem_port"
CONF_GPS_POLL_INTERVAL: Final = "gps_poll_interval"

DEFAULT_GPS_MODEM_ENABLED: Final = False
DEFAULT_GPS_MODEM_PORT: Final = "/dev/ttyUSB3"
DEFAULT_GPS_POLL_INTERVAL: Final = 60

CONF_ENABLE_FIREWALL: Final = "enable_firewall"
CONF_ENABLE_SERVICES: Final = "enable_services"
CONF_ENABLE_VPN: Final = "enable_vpn"
CONF_ENABLE_LED: Final = "enable_led"
CONF_ENABLE_SQM: Final = "enable_sqm"
CONF_ENABLE_LOAD: Final = "enable_load"
CONF_ENABLE_NLBWMON_SENSORS: Final = "enable_nlbwmon_sensors"
CONF_ENABLE_SNORT_SENSORS: Final = "enable_snort_sensors"

CONNECTION_TYPE_UBUS: Final = "ubus"
CONNECTION_TYPE_LUCI_RPC: Final = "luci_rpc"
CONNECTION_TYPE_SSH: Final = "ssh"
CONNECTION_TYPE_UAPI: Final = "uapi"

CONNECTION_TYPE_MAP: Final[dict[str, str]] = {
    CONNECTION_TYPE_UBUS: "ubus (HTTP/HTTPS) (Recommended)",
    CONNECTION_TYPE_UAPI: "uapi (REST API)",
    CONNECTION_TYPE_LUCI_RPC: "LuCI RPC",
    CONNECTION_TYPE_SSH: "SSH (not recommended)",
}

DEFAULT_PORT_UBUS: Final = 80
DEFAULT_PORT_UBUS_SSL: Final = 443
DEFAULT_PORT_SSH: Final = 22
DEFAULT_PORT_LUCI_RPC: Final = 80
DEFAULT_PORT_UAPI: Final = 443
DEFAULT_PORT_UAPI_HTTP: Final = 80
DEFAULT_USERNAME: Final = "root"
DEFAULT_UBUS_PATH: Final = "/ubus"
DEFAULT_UAPI_PATH: Final = "/api/v4"
DEFAULT_UPDATE_INTERVAL: Final = 60
DEFAULT_CONSIDER_HOME: Final = 180
DEFAULT_TRACK_DEVICES: Final = True
DEFAULT_TRACK_WIRED: Final = True
DEFAULT_USE_SSL: Final = False
DEFAULT_VERIFY_SSL: Final = False
DEFAULT_SKIP_RANDOM_MAC: Final = True
DEFAULT_TRUST_STALE_ARP: Final = True
DEFAULT_TRUST_BRIDGE_FDB: Final = True
DEFAULT_REVERSE_DNS: Final = False
DEFAULT_USE_HOSTNAME_AS_NAME: Final = False

DHCP_SOFTWARE_AUTO: Final = "auto"
DHCP_SOFTWARE_DNSMASQ: Final = "dnsmasq"
DHCP_SOFTWARE_ODHCPD: Final = "odhcpd"
DHCP_SOFTWARE_NONE: Final = "none"

DHCP_SOFTWARE_LIST: Final = [
    DHCP_SOFTWARE_AUTO,
    DHCP_SOFTWARE_DNSMASQ,
    DHCP_SOFTWARE_ODHCPD,
    DHCP_SOFTWARE_NONE,
]

CONF_DHCP_SOFTWARE: Final = "dhcp_software"

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.DEVICE_TRACKER,
    Platform.EVENT,
    Platform.LIGHT,
    Platform.NUMBER,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.UPDATE,
    Platform.IMAGE,
]

DATA_COORDINATOR: Final = "coordinator"
DATA_CLIENT: Final = "client"

ATTR_MANUFACTURER: Final = "OpenWrt"
ATTR_MODEL: Final = "Router"

OPENWRT_FIRMWARE_API: Final = "https://firmware-selector.openwrt.org/data/overview.json"
OPENWRT_RELEASE_API: Final = "https://downloads.openwrt.org/.versions.json"

CONF_CUSTOM_FIRMWARE_REPO: Final = "custom_firmware_repo"
CONF_CUSTOM_FIRMWARE_PATTERN: Final = "custom_firmware_pattern"
CONF_ASU_URL: Final = "asu_url"
DEFAULT_ASU_URL: Final = "https://sysupgrade.openwrt.org"

# Result of the Attended Sysupgrade (ASU) availability check
ASU_STATUS_AVAILABLE: Final = "available"
# The server knows the branch but has not indexed it yet (e.g. right after a
# release, when the branch is listed with zero targets). Retry later.
ASU_STATUS_TEMPORARILY_UNAVAILABLE: Final = "temporarily_unavailable"
ASU_STATUS_UNSUPPORTED: Final = "unsupported"
ASU_STATUS_ERROR: Final = "error"

CONF_TARGET_OVERRIDE: Final = "target_override"
CONF_CHECK_FIRMWARE_UPDATES: Final = "check_firmware_updates"
CONF_AUTO_BACKUP: Final = "auto_backup"
CONF_BACKUP_RETENTION_DAYS: Final = "backup_retention_days"

DEFAULT_CHECK_FIRMWARE_UPDATES: Final = True
DEFAULT_BACKUP_RETENTION_DAYS: Final = 30

SENSOR_TYPE_SYSTEM: Final = "system"
SENSOR_TYPE_NETWORK: Final = "network"
SENSOR_TYPE_WIRELESS: Final = "wireless"
SENSOR_TYPE_CLIENTS: Final = "clients"

SIGNAL_STRENGTH_MAP: Final = {
    range(-50, 0): "Excellent",
    range(-60, -50): "Good",
    range(-70, -60): "Fair",
    range(-80, -70): "Weak",
    range(-100, -80): "Very Weak",
}

SERVICE_REBOOT: Final = "reboot"
SERVICE_EXEC: Final = "execute_command"
SERVICE_INIT: Final = "manage_service"
SERVICE_WOL: Final = "wake_on_lan"
SERVICE_UCI_GET: Final = "uci_get"
SERVICE_UCI_SET: Final = "uci_set"
SERVICE_BACKUP: Final = "create_backup"
SERVICE_GENERATE_REPORT: Final = "generate_report"
SERVICE_LIST_STATIC_LEASES: Final = "list_static_leases"
SERVICE_SET_STATIC_LEASE: Final = "set_static_lease"
SERVICE_ADD_STATIC_LEASE: Final = "add_static_lease"
SERVICE_DELETE_STATIC_LEASE: Final = "delete_static_lease"
SERVICE_LIST_DNS_RECORDS: Final = "list_dns_records"
SERVICE_SET_DNS_RECORD: Final = "set_dns_record"
SERVICE_DELETE_DNS_RECORD: Final = "delete_dns_record"
SERVICE_GET_SYSTEM_LOGS: Final = "get_system_logs"
SERVICE_GET_RAW_DATA: Final = "get_raw_data"
SERVICE_READ_FILE: Final = "read_file"

# Optional push receiver (syslog & NetFlow)
CONF_ENABLE_SYSLOG_RECEIVER: Final = "enable_syslog_receiver"
CONF_SYSLOG_PORT: Final = "syslog_port"
CONF_SYSLOG_ALL_MESSAGES: Final = "syslog_all_messages"
CONF_ENABLE_NETFLOW_RECEIVER: Final = "enable_netflow_receiver"
CONF_NETFLOW_PORT: Final = "netflow_port"
CONF_SHOW_IN_SIDEBAR: Final = "show_in_sidebar"
DEFAULT_SHOW_IN_SIDEBAR: Final = False
DEFAULT_SYSLOG_PORT: Final = 5514
DEFAULT_NETFLOW_PORT: Final = 2055
DATA_PUSH_MANAGER: Final = "push_manager"
