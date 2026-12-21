"""Markdown report generators for OpenWrt config/options flows."""

from __future__ import annotations

from typing import Any


def _generate_permission_table(
    perms: Any, translations: dict[str, str] | None = None
) -> str:
    """Generate markdown table for permissions."""

    def t(key: str, default: str) -> str:
        full_key = f"component.openwrt.entity.sensor.config_flow_ui.state.{key}"
        if translations and full_key in translations:
            return translations[full_key]
        return default

    def to_icon(val: bool) -> str:
        return "✅" if val else "❌"

    def get_missing(read: bool, write: bool, name: str, features: list[str]) -> str:
        missing = []
        if not read:
            missing.append(f"{name} {t('permissions_sensors', 'Sensors')}")
        if not write:
            translated_features = []
            for f in features:
                feat_key = f"permissions_feature_{f}"
                translated_features.append(t(feat_key, f.replace("_", " ").title()))

            if translated_features:
                missing.append(f"{name} ({', '.join(translated_features)})")
        return ", ".join(missing) if missing else "-"

    header = (
        f"| {t('permissions_header_subsystem', 'Subsystem')} | "
        f"{t('permissions_header_read', 'Read')} | "
        f"{t('permissions_header_write', 'Write')} | "
        f"{t('permissions_header_missing', 'Missing Features')} |\n"
    )
    header += "| --- | --- | --- | --- |\n"

    rows = [
        f"| {t('permissions_sub_system', 'System')} | {to_icon(perms.read_system)} | {to_icon(perms.write_system)} | {get_missing(perms.read_system, perms.write_system, t('permissions_sub_system', 'System'), ['reboot', 'upgrade', 'backup'])} |",
        f"| {t('permissions_sub_network', 'Network')} | {to_icon(perms.read_network)} | {to_icon(perms.write_network)} | {get_missing(perms.read_network, perms.write_network, t('permissions_sub_network', 'Network'), ['up_down_reconnect'])} |",
        f"| {t('permissions_sub_wireless', 'Wireless')} | {to_icon(perms.read_wireless)} | {to_icon(perms.write_wireless)} | {get_missing(perms.read_wireless, perms.write_wireless, t('permissions_sub_wireless', 'Wireless'), ['toggle_wifi', 'wps_control'])} |",
        f"| {t('permissions_sub_firewall', 'Firewall')} | {to_icon(perms.read_firewall)} | {to_icon(perms.write_firewall)} | {get_missing(perms.read_firewall, perms.write_firewall, t('permissions_sub_firewall', 'Firewall'), ['toggling_rules_redirects'])} |",
        f"| {t('permissions_sub_devices', 'Devices')} | {to_icon(perms.read_devices)} | {to_icon(perms.write_devices)} | {get_missing(perms.read_devices, perms.write_devices, t('permissions_sub_device', 'Device'), ['access_control', 'wake_on_lan', 'kick_client'])} |",
        f"| {t('permissions_sub_vpn', 'VPN')} | {to_icon(perms.read_vpn)} | - | -",
        f"| {t('permissions_sub_sqm', 'SQM')} | {to_icon(perms.read_sqm)} | {to_icon(perms.write_sqm)} | {get_missing(perms.read_sqm, perms.write_sqm, t('permissions_sub_sqm', 'SQM'), ['toggle_sqm', 'change_limits'])} |",
        f"| {t('permissions_sub_services', 'Services')} | {to_icon(perms.read_services)} | {to_icon(perms.write_services)} | {get_missing(perms.read_services, perms.write_services, t('permissions_sub_service', 'Service'), ['start_stop_restart'])} |",
        f"| {t('permissions_sub_leds', 'LEDs')} | {to_icon(perms.read_led)} | {to_icon(perms.write_led)} | {get_missing(perms.read_led, perms.write_led, t('permissions_sub_leds', 'LEDs'), ['control_leds'])} |",
        f"| {t('permissions_sub_mwan3', 'MWAN3')} | {to_icon(perms.read_mwan)} | - | -",
        f"| {t('permissions_sub_batman', 'Batman-adv')} | {to_icon(perms.read_batman)} | - | {get_missing(perms.read_batman, True, t('permissions_sub_batman', 'Batman-adv'), [])}",
        f"| {t('permissions_sub_mqtt', 'MQTT Setup')} | - | {to_icon(perms.write_mqtt)} | {get_missing(True, perms.write_mqtt, t('permissions_sub_mqtt', 'MQTT Setup'), ['deploy_scripts'])} |",
    ]

    return header + "\n".join(rows)


def _generate_package_table(
    packages: Any,
    connection_type: str | None = None,
    translations: dict[str, str] | None = None,
) -> str:
    """Generate markdown table for installed packages."""

    def to_icon(val: bool | None) -> str:
        if val is None:
            return "❓"
        return "✅" if val else "❌"

    def get_missing(
        val: bool | None,
        name: str,
        key: str | None = None,
        required: bool = False,
    ) -> str:
        if val is None:
            return "Check failed"
        if val:
            return "-"

        display_name = name
        if translations and key and key in translations:
            display_name = translations[key]

        if not required:
            return display_name
        return f"{display_name} (required)"

    from ..const import CONNECTION_TYPE_LUCI_RPC

    luci_required = connection_type == CONNECTION_TYPE_LUCI_RPC
    luci_info = (
        "LuCI Web API (required)"
        if luci_required
        else "LuCI Web API (not needed for this connection method)"
    )

    return (
        "| Package | Installed | Missing Features |\n"
        "|---------|-----------|------------------|\n"
        f"| **sqm-scripts** | {to_icon(packages.sqm_scripts)} | {get_missing(packages.sqm_scripts, 'SQM QoS Settings', 'sqm_scripts')} |\n"
        f"| **mwan3** | {to_icon(packages.mwan3)} | {get_missing(packages.mwan3, 'MWAN3 Sensors', 'mwan3')} |\n"
        f"| **iwinfo** | {to_icon(packages.iwinfo)} | {get_missing(packages.iwinfo, 'Enhanced WiFi Info', 'iwinfo')} |\n"
        f"| **etherwake** | {to_icon(packages.etherwake)} | {get_missing(packages.etherwake, 'Wake on LAN', 'etherwake')} |\n"
        f"| **wireguard-tools** | {to_icon(packages.wireguard)} | {get_missing(packages.wireguard, 'WireGuard Sensors', 'wireguard')} |\n"
        f"| **openvpn** | {to_icon(packages.openvpn)} | {get_missing(packages.openvpn, 'OpenVPN Sensors', 'openvpn')} |\n"
        f"| **tailscale** | {to_icon(packages.tailscale)} | {get_missing(packages.tailscale, 'Tailscale Sensors', 'tailscale')} |\n"
        f"| **luci-mod-rpc** | {to_icon(packages.luci_mod_rpc)} | {get_missing(packages.luci_mod_rpc, luci_info, 'luci_mod_rpc', required=luci_required)} |\n"
        f"| **kmod-batman-adv** | {to_icon(packages.batman_adv)} | {get_missing(packages.batman_adv, 'Batman-adv Mesh', 'batman_adv')} |\n"
        f"| **batctl** | {to_icon(packages.batctl)} | {get_missing(packages.batctl, 'Batman-adv Control (batctl)', 'batctl')} |\n"
        f"| **nlbwmon** | {to_icon(packages.nlbwmon)} | {get_missing(packages.nlbwmon, 'Top Bandwidth Hosts Sensor', 'nlbwmon')} |\n"
        f"| **coreutils-stty** | {to_icon(packages.stty)} | {get_missing(packages.stty, 'GPS Modem Tracking (stty)', 'stty')} |\n"
        f"| **coreutils-timeout** | {to_icon(packages.timeout)} | {get_missing(packages.timeout, 'GPS Modem Tracking (timeout)', 'timeout')} |\n"
        f"| **banip** | {to_icon(packages.ban_ip)} | {get_missing(packages.ban_ip, 'banIP Service Control & Sensors', 'ban_ip')} |\n"
        f"| **snort** | {to_icon(packages.snort)} | {get_missing(packages.snort, 'Snort IDS Alerts Sensor', 'snort')} |\n"
        f"| **openssl-util** | {to_icon(getattr(packages, 'openssl_util', None))} | {get_missing(getattr(packages, 'openssl_util', None), 'Backup Generation (OpenSSL)', 'openssl_util')} |\n"
        f"| **coreutils-base64** | {to_icon(getattr(packages, 'coreutils_base64', None))} | {get_missing(getattr(packages, 'coreutils_base64', None), 'Backup Extraction (Base64)', 'coreutils_base64')} |"
    )


def _generate_diagnostic_report(
    results: list[Any], translations: dict[str, str] | None = None
) -> str:
    """Generate markdown for diagnostic report."""

    def t(key: str, default: str) -> str:
        full_key = f"component.openwrt.entity.sensor.config_flow_ui.state.{key}"
        if translations and full_key in translations:
            return translations[full_key]
        return default

    report = [
        f"### {t('diagnostics_header', 'Connection Diagnostic Report')}",
        t(
            "diagnostics_intro",
            "The following checks were performed to identify the issue:",
        ),
        "",
    ]
    for res in results:
        icon = (
            "✅"
            if res.status == "PASS"
            else (
                "❌" if res.status == "FAIL" else "⚠️" if res.status == "WARN" else "ℹ️"
            )
        )
        report.append(f"#### {icon} {res.name}")
        report.append(f"**{t('diagnostics_label_result', 'Result')}:** {res.message}")
        if res.details:
            report.append(
                f"**{t('diagnostics_label_details', 'Details')}:** `{res.details}`"
            )
        if res.remedy:
            report.append(
                f"**💡 {t('diagnostics_label_remedy', 'Remedy')}:** {res.remedy}"
            )
        report.append("")

    return "\n".join(report)
