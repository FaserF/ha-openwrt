<!-- readme:header-start -->
<!-- ha-marketplace:exclude-start -->
<p align="center">
  <img src="https://capsule-render.vercel.app/api?type=waving&color=03a9f4&height=200&section=header&text=OpenWrt&fontSize=44&fontColor=ffffff&fontAlignY=40&desc=Home%20Assistant%20integration%20for%20OpenWrt%20devices&descAlignY=68&descSize=18" alt="OpenWrt Banner" width="100%">
</p>
<!-- ha-marketplace:exclude-end -->

# OpenWrt

<!-- ha-marketplace:exclude-start -->
[![CI](https://github.com/FaserF/ha-openwrt/actions/workflows/ci.yml/badge.svg)](https://github.com/FaserF/ha-openwrt/actions/workflows/ci.yml)
[![Downloads (Current release)](https://img.shields.io/github/downloads/FaserF/ha-openwrt/latest/openwrt.zip?label=Downloads%20(Current%20release)&style=flat-square)](https://github.com/FaserF/ha-openwrt/releases)
[![GitHub Release](https://img.shields.io/github/v/release/FaserF/ha-openwrt?style=flat-square)](https://github.com/FaserF/ha-openwrt/releases)
[![License](https://img.shields.io/github/license/FaserF/ha-openwrt.svg?style=flat-square)](LICENSE)
[![Home Assistant Marketplace (fka HACS)](https://img.shields.io/badge/HA-Marketplace-blue.svg?style=flat-square)](https://my.home-assistant.io/redirect/marketplace_repository/?repository=FaserF/ha-openwrt&category=integration)
[![Add to Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=openwrt)
[![Flagship Website](https://img.shields.io/badge/website-Live_Site-blue.svg?style=flat-square)](https://faserf.github.io/ha-openwrt/)
[![Live Demo](https://img.shields.io/badge/demo-Interactive-success.svg?style=flat-square)](https://faserf.github.io/ha-openwrt/demo/)
[![Documentation](https://img.shields.io/badge/docs-Complete_Reference-blue.svg?style=flat-square)](https://faserf.github.io/ha-openwrt/docs/)
<!-- ha-marketplace:exclude-end -->

Home Assistant integration for OpenWrt devices

## 🧭 Quick Links

| | | | |
| :--- | :--- | :--- | :--- |
| [🌐 Website](https://faserf.github.io/ha-openwrt/) | [🚀 Live Demo](https://faserf.github.io/ha-openwrt/demo/) | [📖 Docs](https://faserf.github.io/ha-openwrt/docs/) | [🐛 Issues](https://github.com/FaserF/ha-openwrt/issues) |
| [📦 Installation](#-installation) | [🏠 All HA Projects](https://fabiseitz.de/ha) | [❤️ Support](#-support-this-project) | [📄 License](#-license) |
<!-- readme:header-end -->

<!-- readme:docs-start -->
## 📖 Documentation & Guides

> Browse the interactive documentation UI at **[https://faserf.github.io/ha-openwrt/docs/](https://faserf.github.io/ha-openwrt/docs/)** — featuring full-text search, dark/light mode, configuration guides, and FAQ.

[📦 Installation](https://faserf.github.io/ha-openwrt/docs/installation/) · [⚙️ Configuration](https://faserf.github.io/ha-openwrt/docs/configuration/) · [🛠️ Troubleshooting](https://faserf.github.io/ha-openwrt/docs/troubleshooting/) · [🧪 Development](https://faserf.github.io/ha-openwrt/docs/development/) · [🛡️ Security](https://faserf.github.io/ha-openwrt/docs/security/) · [📄 Automations](https://faserf.github.io/ha-openwrt/docs/automations/) · [📄 Services](https://faserf.github.io/ha-openwrt/docs/services/) · [📄 Device Tracking](https://faserf.github.io/ha-openwrt/docs/device-tracking/)
<!-- readme:docs-end -->

<!-- readme:custom-start -->
A secure, production-ready Home Assistant integration for OpenWrt devices. Monitor system resources, track connected devices, manage WiFi radios, execute commands, and natively update firmware directly from Home Assistant.

## ✨ Features

- **VPN Monitoring**:
  - Tracks status (Up/Down) for WireGuard and OpenVPN tunnels.
  - Monitors throughput (RX/TX) and detailed WireGuard peer statistics (handshake, transfer, allowed IPs).
  - **Tailscale Integration**: Daemon backend state (`running`, `stopped`, `needs_login`, `starting`), login identity, active exit node, and peer count with native Reconnect and Re-authenticate buttons.
- **Security & Threat Detection**:
  - **AdBlock / Simple-AdBlock**: Track status, blocked domain counts, and toggle filtering.
  - **Ban-IP**: Monitor banned IP counts and service state.
  - **Snort IDS**: Monitors Snort Intrusion Detection System alert logs with real-time alert counts and threat metadata.
  - **Firewall Connection Tracking (Conntrack)**: Real-time tracking of active network connections, maximum limit, and connection table utilization percentage.
- **Network & Connectivity**:
  - **Latency/Ping**: Monitor network latency to a target (e.g. 8.8.8.8) with packet loss tracking.
  - **DHCP Monitoring**: Track the number of active DHCP leases.
  - **Public IP**: Track your external WAN IP address with change detection.
  - **Advanced Interface Diagnostics**: Individual sensors/attributes for IPv6 addresses, link speed (Mbps), duplex mode, and interface uptime.
  - **Multi-WAN (mwan3)**: Per interface an online binary sensor, the online ratio since the router booted, and a status sensor with mwan3's tracking state: `online`, `connecting` (answers again, recovery checks still running), `offline`, `disabled` (interface down) or `disconnecting`. Latency and packet loss sensors only have values if `check_quality` is enabled for the interface in mwan3 (which also lets mwan3 fail over on high latency or loss); without it mwan3 measures neither and the sensors are unavailable.
- **4G/5G QModem & GPS Support (ModemManager & NMEA)**:
  - Comprehensive signal diagnostics: RSRP, RSRQ, RSSI, SINR for LTE and 5G.
  - Device health: Modem temperature, voltage, and ISP detection.
  - SIM status: Tracking SIM slots and connectivity state.
  - **GPS Location Tracking**: Real-time `device_tracker` GPS entity providing latitude, longitude, altitude, and speed from modem NMEA output (via `stty` + `timeout`).
- **Configurable Control**:
  - **WiFi TX Power**: Native slider to control transmission power of WiFi radios.
  - **SQM (Smart Queue Management)**:
    - Control enabled state of SQM instances.
    - Set download and upload limits (Mbps) via native number sliders.
    - Diagnostic sensors for configured interface, qdisc, and setup script.
  - **Service Management**: Monitor, start, stop, and restart system services (e.g., AdGuard Home, OpenVPN, Samba).
  - **Security & Ad-Blocking**:
  - **AdBlock/Simple-AdBlock**: Track status, blocked domain counts, and toggle filtering.
  - **Ban-IP**: Monitor banned IP counts and service state.
- **System Monitoring**:
  - **Resource Usage**: Monitor CPU usage, Memory (Total/Used/Free/Cached/Buffered), and Swap.
  - **Storage**: Track disk usage and free space for multiple mount points.
  - **Process Monitoring**: Tracks top CPU and memory consuming processes for real-time performance troubleshooting.
  - **System Logs**: Diagnostic sensor that monitors for critical system errors.
  - **USB Devices**: Monitor connected hardware via USB ports.
  - **Reboot Required**: Alerts you when the router needs a restart (e.g., after kernel updates).
- **Backup & Commands**: Trigger configuration backups or execute arbitrary shell commands directly from HA.
- **Parental Control & Device Management**:
  - **Internet Access Control**: Per-device "Internet Access" switches to block/allow traffic (Fritz!Box style).
  - **Wireless Management**: WPS control switches and buttons to disconnect specific wireless clients.
- **Smart Tracking & Events**:
  - **Multi-source Device Tracking**: Combines DHCP leases with ARP/NDP tables (`ip neigh`) for instant and reliable presence detection.
  - **Selective Device Tracking**: Multi-select dropdown in setup and options flow to track only chosen devices. Device labels are enriched with friendly hostnames from DHCP leases, Home Assistant Device Registry, cross-AP shared registries, and hardware MAC vendor lookups (Apple, Samsung, Raspberry Pi, Espressif, etc.), with multiline text input for manual/stealth MACs.
  - **Persistent History**: Tracks `initially_seen` and `last_seen` timestamps for every device, persisting across Home Assistant restarts.
  - **Connection Type Detection**: Automatically identifies if a device is connected via `wired` or a specific WiFi band (`2.4GHz`, `5GHz`, `6GHz`).
  - **Topology Mapping**: Wireless clients are automatically linked to their respective Access Point via the `via_device` attribute.
  - **Reverse DNS (PTR)**: Optional reverse DNS resolution to resolve hostnames for devices lacking DHCP names.
  - **Infrastructure Filtering**: Automatically identifies and filters out the router's own network interfaces to prevent circular self-tracking.
  - **New Device Event**: Fires `openwrt_new_device` when previously unknown MAC addresses are discovered.
- **MQTT Presence Detection (Optional)**:
  - Integration with native presence detection scripts provided by this project.
  - High-performance, low-latency tracking via MQTT events instead of polling.
  - Automatic script deployment and configuration directly from the Home Assistant UI.
  - With the Mosquitto broker app, a separate MQTT login for each router is created and managed for you.

  > [!IMPORTANT]
  > **Randomized MACs**: The "Ignore devices with randomized MAC addresses" option currently **only applies to native device tracking**. MQTT presence detection (via native scripts) will still track and create entities for randomized MAC addresses if they connect to your WiFi.
- **Advanced Diagnostics**:
  - **UPnP Mappings**: Track active UPnP and NAT-PMP port forwardings.
  - **Refined Naming**: Routers are primarily identified by their product model (e.g. "Xiaomi AX3600") for a premium dashboard look.
  - **LLDP Neighbors**: Discover and monitor physical port connections via the LLDP protocol (if available on the router).
  - **NLBWMon Top Bandwidth Hosts** (opt-in): When `nlbwmon` is installed, a dedicated sensor ranks the top 5 bandwidth consumers on your network. State = total tracked host count; attributes include per-host hostname, IP, MAC, connections, and human-readable RX/TX totals. Requires `file.exec` rpcd ACL for `/usr/sbin/nlbw`. Updated every 60 seconds independently of the main poll interval.
- **Batman-adv Mesh Support**:
  - **Topology Overview**: Monitor mesh neighbors, originators (nodes), and gateways.
  - **Link Quality**: Track Transmit Quality (TQ) sensors for each mesh neighbor.
  - **Client Routing**: Automatically track which mesh node a mobile client is currently connected to.
  - **Status**: Monitor mesh activity status.
- **Optimized for Large Environments**:
  - Parallel API calls and background platform loading prevent Home Assistant blocking warnings and ensure smooth startup even with 100+ devices.
- **Native Experience**:
  - **Full Localization**: English and German translations included.
  - **HA Repairs**: Integrated check for missing packages and permission issues. A failed login starts Home Assistant's re-authentication.

## 🔌 Recommended Hardware & Ecosystem Links

| Device / Service | Integration Use Case | Link |
| :--- | :--- | :--- |
| **OpenWrt-compatible Wi-Fi 6/7 Routers & Gateways** | Native Ubus/RPC, WireGuard, SQM & presence detection in Home Assistant | [Official Device Page →](https://openwrt.org/toh/start) |
| **Home Assistant Green / Yellow Hub** | Dedicated, power-efficient 24/7 smart home appliance | [Official Device Page →](https://fabiseitz.de/go/ha-hardware) |

<!-- ha-marketplace:exclude-start -->
## ⚙️ Configuration

> 🛡️ **Security Note**: Before configuring the integration, please read our [Security Best Practices](SECURITY.md) regarding dedicated accounts, restricting permissions, and connection methods. Using `root` is supported but not recommended.

Adding your OpenWrt router is done entirely via the UI (**Settings > Devices & Services > Add Integration > OpenWrt**) with **no YAML required**. Supported connection methods include **Ubus (HTTP/HTTPS)** (recommended), **uapi (REST API)**, **LuCI RPC**, and **SSH**.

For full details, see the documentation sub-pages:

- [Configuration, Connection Methods, Required Permissions & Packages, and Options Flow](docs/configuration.md)
- [Permissions Guide & ubus ACLs](docs/permissions.md) (and [example ACL](docs/examples/ubus-acl.json))
- [Device Tracking Options](docs/device-tracking.md)

## 🧱 Services

Available services include `openwrt.reboot`, `openwrt.manage_service`, `openwrt.execute_command`, `openwrt.uci_get`, `openwrt.uci_set`, `openwrt.wake_on_lan`, `openwrt.create_backup`, `openwrt.generate_report`, `openwrt.get_system_logs`, static DHCP lease management, and local DNS record management.

See the full reference in [Services](docs/services.md).

## 📖 Automation Examples

Ready-to-use YAML blueprints cover weekly reboots, WAN disconnect and error alerts, firmware update notifications, guest WiFi toggles, LED night mode, port forwarding schedules, parental controls, bandwidth/NLBWMon alerts, Wake on LAN, resource usage alerts, VPN outages, new device alerts, pre-update backups, latency notifications, SQM schedules, WiFi optimization, and modem ISP change alerts.

See all examples in [Automation Examples](docs/automations.md).

## Firmware Updates

The firmware update entity supports official OpenWrt releases, snapshots, Attended Sysupgrade (ASU), automated pre-update backups with retention pruning, SHA256 checksum verification, and custom GitHub Release repositories.

See the full matrix and safety notes in [Firmware Updates](docs/firmware-updates.md).

---

## ❓ Troubleshooting & FAQ

Common topics covered in [Troubleshooting & FAQ](docs/troubleshooting.md):

- "Access Denied" or permission errors (LuCI RPC fallback, `/etc/config/rpcd`, missing ACLs after sysupgrade)
- Router visible, but no client devices
- Restricted ubus user & wired ARP tracking (`/proc/net/arp` symlink ACL paths)
- Sensors showing "Unavailable" or hidden AP-mode WiFi sensors
- "Internet Access" firewall switches
- Devices behind external Access Points, ARP/FDB aging, and "Away" delay tuning
- Required MQTT Presence permissions

## 🧑‍💻 Development

This project uses modern Python development tools:

- `ruff` for linting and formatting
- `mypy` for static typing
- `pytest` for unit testing

### Setup

```bash
python3 -m venv venv
source venv/bin/activate
make install
```

### Pre-commit

Before committing, run tests and linters:

```bash
make check
```

## 💖 Credits & Acknowledgements

- **Main Author**: [FaserF](https://github.com/FaserF)
- **MQTT Presence Detection**: Native presence detection support included in this project.
  - *Disclaimer*: The MQTT presence feature is a native script implementation. This functionality is provided "as-is" and is NOT officially supported by the main `ha-openwrt` integration. Bugs should be reported to this repository.

- **[kvj/hass_openwrt](https://github.com/kvj/hass_openwrt)**: The original repository which served as the inspiration and reference for OpenWrt integration concepts.
- **[Home Assistant `fritz` Integration](https://github.com/home-assistant/core/tree/dev/homeassistant/components/fritz)**: The official Fritz!Box integration, which served as the gold standard for feature parity, particularly regarding the robust `device_tracker` scanner implementation and multi-platform architecture.
- **[stevenrudolphcom/telekom-devices](https://github.com/stevenrudolphcom/telekom-devices)** ([@stevenrudolphcom](https://github.com/stevenrudolphcom)): Inspiration and initial implementation of the optional Lovelace Router Flyout Card (`www/router-flyout-card.js`) and `Refresh Router Details` button pattern.
<!-- readme:custom-end -->

<!-- readme:install-start -->
<!-- ha-marketplace:exclude-start -->
## 📦 Installation

### Home Assistant Marketplace (fka HACS) (Recommended)

1. Open **Home Assistant Marketplace** (or **HACS**) in Home Assistant.
2. Search for **ha-openwrt** (or add `https://github.com/FaserF/ha-openwrt` as a custom repository).
3. Download the integration and restart Home Assistant.
4. Add the integration via **Settings → Devices & Services → Add Integration** (`openwrt`).

> 💡 **Browse all FaserF Home Assistant integrations & add-ons:** [https://fabiseitz.de/ha](https://fabiseitz.de/ha)

<!-- ha-marketplace:exclude-end -->
<!-- readme:install-end -->

<!-- readme:support-start -->
## ❤️ Support This Project

> I maintain this project in my **free time** — bug hunting, new features, and testing on real hardware. Every donation helps keep open-source projects independent and 100% free.

<div align="center">

[![GitHub Sponsors](https://img.shields.io/badge/Sponsor%20on-GitHub-%23EA4AAA?style=for-the-badge&logo=github-sponsors&logoColor=white)](https://github.com/sponsors/FaserF)&nbsp;&nbsp;
[![PayPal](https://img.shields.io/badge/Donate%20via-PayPal-%2300457C?style=for-the-badge&logo=paypal&logoColor=white)](https://paypal.me/FaserF)

</div>

More sponsorship options: [https://github.com/sponsors/FaserF](https://github.com/sponsors/FaserF)
<!-- readme:support-end -->

<!-- readme:footer-start -->
## 🤖 Autonomous Agent Commands

Interact with `faserf-hermes-agent[bot]` in issues and pull requests:

- `@faserf-hermes-agent review` — Request an on-demand automated code review.
- `@faserf-hermes-agent resolve` — Request autonomous investigation and bugfix PR generation.
- `@faserf-hermes-agent help` — Display supported commands and capabilities.

## 🤝 Contributing

Contributions, issues, and feature requests are welcome via the [issues page](https://github.com/FaserF/ha-openwrt/issues).

## 📄 License

Distributed under the [MIT License](LICENSE).
<!-- readme:footer-end -->
