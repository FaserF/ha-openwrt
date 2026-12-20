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
[![Documentation](https://img.shields.io/badge/docs-Astro_Starlight-blue.svg?style=flat-square)](https://faserf.github.io/ha-openwrt/)
<!-- ha-marketplace:exclude-end -->

Home Assistant integration for OpenWrt devices

## 🧭 Quick Links

| | | | |
| :--- | :--- | :--- | :--- |
| [📖 Docs](https://faserf.github.io/ha-openwrt/) | [✨ Features](#-features) | [📦 Installation](#-installation) | [🐛 Issues](https://github.com/FaserF/ha-openwrt/issues) |
| [🏠 All HA Projects](https://fabiseitz.de/ha) | [🤝 Contributing](#-contributing) | [❤️ Support](#-support-this-project) | [📄 License](#-license) |
<!-- readme:header-end -->

<!-- readme:docs-start -->
## 📖 Documentation & Guides

> Browse the interactive documentation UI at **[https://faserf.github.io/ha-openwrt/](https://faserf.github.io/ha-openwrt/)** — featuring full-text search, dark/light mode, configuration guides, and FAQ.

[📦 Installation](https://faserf.github.io/ha-openwrt/installation/) · [⚙️ Configuration](https://faserf.github.io/ha-openwrt/configuration/) · [🛠️ Troubleshooting](https://faserf.github.io/ha-openwrt/troubleshooting/) · [🧪 Development](https://faserf.github.io/ha-openwrt/development/) · [🛡️ Security](https://faserf.github.io/ha-openwrt/security/) · [📄 Automations](https://faserf.github.io/ha-openwrt/automations/) · [📄 Community Announcement](https://faserf.github.io/ha-openwrt/community-announcement/) · [📄 Device Tracking](https://faserf.github.io/ha-openwrt/device-tracking/)
<!-- readme:docs-end -->

<!-- readme:custom-start -->
A secure, production-ready Home Assistant integration for OpenWrt devices. Monitor system resources, track connected devices, manage WiFi radios, execute commands, and natively update firmware directly from Home Assistant.

## 🧭 Quick Links

| | | | |
| :--- | :--- | :--- | :--- |
| [📖 Documentation Site](https://faserf.github.io/ha-openwrt/) | [✨ Features](#-features) | [📦 Installation](#-installation) | [⚙️ Configuration](#️-configuration) |
| [🛡️ Security](SECURITY.md) | [🛠️ Options](#️-options-flow) | [🧱 Services](#-services) | [📖 Automations](#-automation-examples) |
| [❓ FAQ](#-troubleshooting--faq) | [🧑‍💻 Development](#-development) | [💖 Credits](#-credits--acknowledgements) | [📄 License](#-license) |

### Why use this integration?

While you can monitor routers via SNMP or ping trackers, this integration uses native OpenWrt APIs (Ubus/RPC) to provide deep, reliable integration without the overhead of polling generic network protocols. This means instant device tracking via modern ARP/NDP tables, full control over firewall rules and radios, and even the ability to compile firmware directly from your dashboard.

Supports **OpenWrt 25.12** and newer (older versions are supported via `opkg` fallback). This integration natively supports both `apk` and `opkg` package managers, ensuring future compatibility with the latest OpenWrt releases.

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

## ❤️ Support This Project

> I maintain this integration in my **free time alongside my regular job** — bug hunting, new features, testing on real devices. Test hardware costs money, and every donation helps me stay independent and dedicate more time to open-source work.
>
> **This project is and will always remain 100% free.** There are no "Premium Upgrades", paid features, or subscriptions. Every feature is available to everyone.
>
> Donations are completely voluntary — but the more support I receive, the less I depend on other income sources and the more time I can realistically invest into these projects. ??

<div align="center">

</div>

---

## 🔌 Recommended Hardware & Ecosystem Links

| Device / Service | Integration Use Case | Link |
| :--- | :--- | :--- |
| **OpenWrt-compatible Wi-Fi 6/7 Routers & Gateways** | Native Ubus/RPC, WireGuard, SQM & presence detection in Home Assistant | [Official Device Page →](https://openwrt.org/toh/start) |
| **Home Assistant Green / Yellow Hub** | Dedicated, power-efficient 24/7 smart home appliance | [Official Device Page →](https://fabiseitz.de/go/ha-hardware) |

<!-- ha-marketplace:exclude-start -->
## 📦 Installation

### Home Assistant Marketplace (fka HACS) (Recommended)

This integration is fully compatible with the official **Home Assistant Marketplace (fka HACS)** (and classic Home Assistant Marketplace (fka HACS) setups).

> [!NOTE]
> This integration is available as a custom repository. The pull request for default inclusion is [pending / approved](https://github.com/hacs/default/pull/6270).

1. Navigate to **Marketplace** (or **Home Assistant Marketplace (fka HACS)** in older versions) in your Home Assistant sidebar.
2. Open the overflow menu (three dots) in the top-right corner and select **Custom repositories**.
3. Enter `FaserF/ha-openwrt` with the type / category **Integration** and click **Add**.
4. Find and select **OpenWrt** in the list.
5. Click **Download** / **Install** and restart Home Assistant when prompted.

### Manual Installation

1. Download the latest release (`Source code (zip)` or `openwrt.zip`) from the [Releases page](https://github.com/FaserF/ha-openwrt/releases).
2. If using `openwrt.zip`, extract its contents into a newly created `custom_components/openwrt` folder in your Home Assistant configuration directory (or copy `custom_components/openwrt` from `Source code (zip)`).
3. Restart Home Assistant.
<!-- ha-marketplace:exclude-end -->

## ⚙️ Configuration

> 🛡️ **Security Note**: Before configuring the integration, please read our [Security Best Practices](SECURITY.md) regarding dedicated accounts, restricting permissions, and connection methods. Using `root` is supported but not recommended.

Adding your OpenWrt router is entirely done via the UI. **No YAML configuration is required.**

1. Navigate to **Settings > Devices & Services** in Home Assistant.
2. Click **Add Integration** and search for **OpenWrt**.
3. Follow the guided setup:
   - Select your connection method: **Ubus (HTTP/HTTPS)** is highly recommended for full sensor, device tracking, and service control support.
   - Enter your router's IP/Hostname and credentials (Username + Password for Ubus/LuCI/SSH, or an API Bearer Token for **uapi**).
   - For Ubus, ensure the `uhttpd-mod-ubus` package is installed on your router.
   - For **uapi**, ensure the `uapi` package (`>= 4.x`) is installed on your router and mint a scoped token via `uapi-token create --name homeassistant --scope '*:ro' --scope 'wireless:rw' --scope 'firewall:rw' --scope 'sqm:rw' --scope 'packages:rw'`.
   - **Account Provisioning**: If connecting as `root`, the integration can create a dedicated `homeassistant` user with separate credentials and configure its ACLs. The provisioned account can execute shell commands as root; it is not a restricted or read-only account.
   - **Connection Diagnostics**: If setup fails, a detailed diagnostic report will be displayed to help you identify the cause (e.g. firewall blocking, missing packages, or incorrect ACLs).

### Supported Connection Methods

| Feature | **Ubus (Recommended)** | **uapi (REST API)** | **LuCI RPC** | **SSH** |
|:--- |:---:|:---:|:---:|:---:|
| **Performance** | 🚀 Very Fast | 🚀 Very Fast | 🚄 Fast | 🐌 Slow |
| **Ease of Setup** | ✅ Easy | ✅ Easy (Bearer Token) | ✅ Easy | ⚠️ Complex |
| **Permissions** | ACLs; shell grants allow root-level execution | 🔐 Scoped Bearer Tokens | 🔓 Permissive | 👑 Full (Root) |
| **Reliability** | ✅ High | ✅ High | ✅ High | ⚠️ Moderate |
| **Device Tracking** | ✅ Instant | ⚠️ DHCP leases only (no ARP/station list) | ✅ Instant | ✅ Fast |
| **Backups/Update** | ✅ Full | ❌ Not supported by uapi | ✅ Full | ❌ Limited |

#### 🔑 Which method should I choose?

1.  **Ubus (HTTP/HTTPS) (Recommended)**: The gold standard. Provides full sensor coverage, instant ARP/Wi-Fi device tracking, reboot, backups, and service control.
2.  **uapi (REST API)**: Modern token-authenticated REST API (`openwrt-iac/uapi`, `/api/v4`). Ideal if you already use `uapi` for Infrastructure-as-Code and want scoped Bearer token auth without `rpcd` passwords, though `uapi` does not expose ARP neighbors, per-client Wi-Fi station lists, reboot, shell commands, or backups.
3.  **LuCI RPC**: The perfect fallback. If Ubus is giving you "Access Denied" errors (common on newer OpenWrt SNAPSHOTs or restricted firmware), **switch to LuCI RPC**. It often has more permissive default access to system sensors like temperature and client lists.
4.  **SSH**: Use only if HTTP/HTTPS is not possible or if you need to bypass all RPC restrictions entirely. Note that SSH causes higher CPU load on the router during polling.

### ⚠️ Known Ubus Limitations

When using the **Ubus** connection method, some sensors may be unavailable (showing as 0 or missing) depending on your OpenWrt version and RPC ACL configuration:

- **CPU Usage**: Many OpenWrt releases do not expose CPU statistics directly via Ubus. The integration attempts to read `/proc/stat`, but this is often restricted by default `rpcd` ACLs. If CPU usage stays at 0%, this is likely a permission limitation.
- **System Temperature**: Access to thermal data (e.g., `/sys/class/thermal/...`) is frequently restricted via Ubus. If the temperature sensor is missing, these restrictions are the usual cause. Boards without a thermal sensor, such as many MT7621 routers, never get one.
- **Disk/Storage Usage**: Similar to CPU/Temp, detailed filesystem info might be restricted.

**Check the ACLs first**: Both the ubus method and the requested file path must be authorized. See the [permissions guide](docs/permissions.md) for `/proc/stat`, thermal paths and symlink targets before changing connection methods.

### Required Permissions

For ubus accounts, see the [permissions guide](docs/permissions.md) and [example ACL](docs/examples/ubus-acl.json) for method, UCI configuration and file-path grants. The full-feature example includes root-equivalent shell execution; choose permissions for the features you intend to use.

The integration uses the following subsystems:

| Subsystem | Description | Write Permission Required for |
|-----------|-------------|-------------------------------|
| **System** | Read router info, stats (Hostname, Load, Memory, Temp, Storage) | Rebooting router, sysupgrade, backups |
| **Network** | Read interfaces, bytes/packets counters, speeds | Toggling & reconnecting interfaces |
| **Wireless** | Read WiFi radios, SSIDs, signal levels, client lists | Toggling radios/SSIDs, WPS control |
| **Firewall** | Read firewall rules & port forwards | Toggling rules/forwards, Parental Control (Device Blocking) |
| **Devices** | Read DHCP Leases, ARP/Neighbor table (Connected devices) | Wake on LAN, Kicking wireless clients |
| **VPN** | Read WireGuard & OpenVPN status | - |
| **UPnP** | Read active UPnP/NAT-PMP port mappings | - |
| **SQM** | Read SQM instance status | Toggling SQM, Changing bandwidth limits |
| **Services** | Read active system services (OpenVPN, AdGuard, etc.) | Toggling & restarting services |
| **LEDs** | Read current state of router LEDs | Toggling LEDs, changing brightness |
| **MWAN3** | Read Multi-WAN load balancing status (with ubus: the `mwan3.status` call) | - |
| **MQTT Presence** | Automatic deployment of presence scripts | Deploying/Updating scripts (requires `file.exec`) |
| **NLBWMon** | Top Bandwidth Hosts sensor — reads per-host traffic via `nlbw` CLI (requires `file.exec` for `/usr/sbin/nlbw`) | - |

During setup, the integration will check your user's permissions and display a summary of available features.

### Required Packages

Some features require additional OpenWrt packages to be installed on your router. During setup, the integration will check if these are installed.

| Package | Missing Features |
|---------|------------------|
| **sqm-scripts** | SQM QoS Settings (Limits, Toggles) |
| **mwan3** | MWAN3 Sensors (Load balancing status) |
| **iwinfo** | Enhanced WiFi Info (Bitrate, detailed signal diagnostics) |
| **etherwake** | Wake on LAN functionality |
| **wireguard-tools** | WireGuard VPN Sensors |
| **openvpn** | OpenVPN Sensors |
| **tailscale** | Tailscale VPN Sensors and Control Buttons |
| **luci-mod-rpc** | LuCI RPC Web API (Required for LuCI RPC connection mode) |
| **adblock** / **simple-adblock** | AdBlock domain filtering sensors and toggles |
| **banip** | banIP service control and banned IP sensors |
| **snort** | Snort IDS alerts and security monitoring |
| **kmod-batman-adv** | Batman-adv Mesh Support (Kernel module) |
| **batctl-default** or **batctl-full** | Batman-adv Control (Required for mesh data; `batctl-tiny` cannot list originators/neighbors/gateways, so only the mesh state is shown) |
| **nlbwmon** | NLBWMon Top Bandwidth Hosts sensor (opt-in, requires `file.exec` rpcd ACL) |
| **coreutils-stty** / **coreutils-timeout** | GPS Modem Tracking via serial NMEA interface |
| **openssl-util** | CLI backup generation on modern OpenWrt releases |
| **coreutils-base64** | CLI backup extraction and transmission fallback |

### 🛠️ Options Flow

After configuration, click **Configure** on the integration page to adjust performance and tracking behavior.

#### 📡 Device Tracking Settings Explained

You can control how the integration handles network clients (PCs, phones, IoT devices). These settings help you balance detail vs. dashboard clutter.

| Option | Effect when **ON** | Effect when **OFF** |
|:--- |:--- |:--- |
| **Track network clients** | Creates individual `device_tracker` entities, signal sensors, and control switches (WoL, Internet Access) for every device. | **No individual device entities** are created. Recommended for large networks to prevent Home Assistant database bloat. MQTT presence detection is turned off too, and its scripts are removed from the router, since it only feeds the device trackers. |
| **Include wired devices** | Tracks every device in the ARP/Neighbor table, including wired PCs and servers. | **Only WiFi clients** are tracked. Ideal if you only care about mobile presence detection. |
| **Force Wireless MACs** | Manually flags specific MAC addresses as **wireless**. | Use this if your devices are behind a **third-party Access Point (e.g. UniFi)**. These devices often appear as "wired" to the main router, which causes them to stay "home" indefinitely due to stale ARP entries. Flagging them as wireless ensures they are correctly marked "away" when they roam off the network. |

> [!CAUTION]
> **Random MAC Limitation**: The "Ignore devices with randomized MAC addresses" option only works for the native device tracking platform. If you enable **MQTT Presence Detection**, the native scripts on the router will continue to report all clients, including those with randomized MACs.

<!-- -->

> [!TIP]
> **Summary Sensors stay active!** Even if you disable "Track network clients", the **Connected Clients** and **Wireless Clients** sensors will always show the correct total count of active devices on your network.

#### Other Options

- **Selective Device Tracking**: Pick specifically which discovered devices to track from an alphabetically sorted dropdown with friendly names, or enter custom MAC addresses manually.
- **Update Interval**: How frequently to poll data (default 30s). Adjust based on your router's performance.
- **Consider Home**: Set the grace period (in seconds) for device presence detection (prevents devices from switching to "Away" during brief sleep cycles). Default is 180s.
- **DHCP Software**:
  - `Auto-detect`: Best for most users.
  - `dnsmasq`: Uses `/tmp/dhcp.leases`.
  - `odhcpd`: Uses `ubus call dhcp ipv4leases`.
  - `none`: Disables dynamic IP/hostname resolution to save resources.
- **Automated Backups & Retention**: Enable automatic daily router configuration backups with configurable retention (default: 7 days).
- **GPS Modem Tracking**: Enable/disable NMEA GPS location polling and customize GPS poll interval (10s to 86400s).
- **Reverse DNS (PTR)**: Enable reverse DNS resolution for unnamed IP/ARP entries.
- **Trust Stale ARP / Bridge FDB**: Control ARP and bridge forwarding table reachability heuristics.
- **Custom Firmware Repo**: Provide a GitHub repo (e.g., `owner/repo`) if you use custom OpenWrt community builds to check for updates.
- **Attended Sysupgrade Server**: Configure the URL for the ASU server (default: `https://sysupgrade.openwrt.org`).
- **Enable NLBWMon Top Hosts Sensor** (default: off): When enabled, creates a sensor that ranks the top 5 bandwidth-consuming hosts using the `nlbw` CLI. Requires `nlbwmon` to be installed on the router and `file.exec` rpcd permission for `/usr/sbin/nlbw`. The integration automatically checks for availability at startup and skips entity creation if the binary is not found.

## 🧱 Services

The integration provides several powerful services for advanced control.

### `openwrt.reboot`

Reboots the OpenWrt router.

- **`entry_id`**: (Optional) The config entry ID of the router to reboot.

### `openwrt.manage_service`

Manage system services (init.d) on the router.

- **`service_name`**: The name of the service (e.g., `dnsmasq`).
- **`action`**: One of `start`, `stop`, `restart`, `enable`, `disable`.

### `openwrt.execute_command`

Execute arbitrary shell commands on your router.

- **`command`**: The command to run (e.g., `/etc/init.d/uhttpd restart`).

### `openwrt.uci_get`

Read a value from the UCI configuration. Returns the value as a service response.

- **`config`**, **`section`**, **`option`**: The UCI path components.

### `openwrt.uci_set`

Modify any UCI setting and commit the change immediately.

- **`config`**, **`section`**, **`option`**, **`value`**: The target setting.

### `openwrt.wake_on_lan`

Send a Magic Packet through the router to wake up a device.

- **`mac`**: Target MAC address.
- **`interface`**: (Optional) The interface to use (e.g., `br-lan`).

### `openwrt.create_backup`

Triggers a configuration backup and returns the path to the backup file.

## 📖 Automation Examples

<details>
<summary><strong>🔄 Reboot Router Weekly</strong></summary>

```yaml
alias: "Router: Weekly Reboot"
trigger:
  - platform: time
    at: "03:00:00"
condition:
  - condition: time
    weekday:
      - sun
action:
  - device_id: <YOUR_OPENWRT_DEVICE_ID>
    domain: button
    entity_id: button.openwrt_reboot_router
    type: press
```

</details>

<details>
<summary><strong>🚨 Notification on WAN Disconnect</strong></summary>

```yaml
alias: "Router: WAN Disconnect Notification"
trigger:
  - platform: state
    entity_id: binary_sensor.openwrt_wan_connected
    to: "off"
    for:
      minutes: 1
action:
  - service: notify.notify
    data:
      title: "🚨 Internet Connection Lost"
      message: "The main WAN interface on the OpenWrt router went down."
```

</details>

<details>
<summary><strong>🔄 Firmware Update Notification</strong></summary>

```yaml
alias: "Router: Firmware Update Available"
trigger:
  - platform: state
    entity_id: update.openwrt_firmware
    attribute: latest_version
action:
  - service: notify.notify
    data:
      title: "🔄 OpenWrt Update Available"
      message: >-
        A new firmware update ({{ state_attr('update.openwrt_firmware', 'latest_version') }})
        is available for your router!
```

</details>

<details>
<summary><strong>📡 Toggle Guest WiFi via Dashboard</strong></summary>

```yaml
alias: "Router: Toggle Guest WiFi"
trigger:
  - platform: state
    entity_id: input_boolean.guest_wifi_toggle
action:
  - service: switch.turn_{{ trigger.to_state.state }}
    target:
      entity_id: switch.openwrt_wireless_guest
```

</details>

<details>
<summary><strong>🖥️ Execute Custom Command on Router</strong></summary>

```yaml
alias: "Router: Clear DNS Cache"
trigger:
  - platform: state
    entity_id: input_button.clear_router_dns
action:
  - service: openwrt.execute_command
    data:
      command: "/etc/init.d/dnsmasq restart"
    target:
      device_id: <YOUR_OPENWRT_DEVICE_ID>
```

</details>

<details>
<summary><strong>💡 LED Night Mode - Turn off LEDs at Night</strong></summary>

Turn off all router LEDs after midnight and turn them back on in the morning.

```yaml
alias: "Router: LED Night Mode Off"
trigger:
  - platform: time
    at: "00:00:00"
action:
  - service: light.turn_off
    target:
      entity_id:
        - light.openwrt_led_power
        - light.openwrt_led_wan
        - light.openwrt_led_wireless

---

alias: "Router: LED Morning Mode On"
trigger:
  - platform: time
    at: "07:00:00"
action:
  - service: light.turn_on
    target:
      entity_id:
        - light.openwrt_led_power
        - light.openwrt_led_wan
        - light.openwrt_led_wireless
```

</details>

<details>
<summary><strong>🌐 Port Forwarding Security: Disable at Night</strong></summary>

Automatically disable sensitive port forwarding rules during night hours to reduce your attack surface.

```yaml
alias: "Security: Disable Port Forwards (Night)"
trigger:
  - platform: time
    at: "23:00:00"
action:
  - service: switch.turn_off
    target:
      entity_id:
        - switch.openwrt_port_forward_ssh_external
        - switch.openwrt_port_forward_vpn_server
```

</details>

<details>
<summary><strong>👶 Parental Control: Internet Schedule</strong></summary>

Automatically disable internet access for specific devices during homework or bed time. Uses the Fritz-style "Internet Access" switches.

```yaml
alias: "Guard: Child Internet Off (Bedtime)"
trigger:
  - platform: time
    at: "20:30:00"
action:
  - service: switch.turn_off
    target:
      entity_id:
        - switch.openwrt_internet_access_ipad_kids
        - switch.openwrt_internet_access_gaming_pc
```

</details>

<details>
<summary><strong>🏎️ Dynamic Bandwidth Alert (Mbps)</strong></summary>

Get notified if a specific interface exceeds a throughput threshold (e.g. 100 Mbps) for longer than 10 minutes.

```yaml
alias: "Network: High Sustained Throughput"
trigger:
  - platform: numeric_state
    entity_id: sensor.openwrt_wan_rx_rate
    above: 100
    for:
      minutes: 10
action:
  - service: notify.mobile_app_faserf
    data:
      title: "🏎️ Sustained High Download Rate"
      message: "WAN interface has been saturating over 100Mbps for 10 minutes."
```

</details>

<details>
<summary><strong>📊 Alert When a Single Host Dominates Bandwidth</strong></summary>

Trigger a notification when the top bandwidth consumer has transferred more than 10 GB in the current accounting period — useful for catching runaway downloads or misconfigured devices. Requires `nlbwmon` and the **Enable NLBWMon Top Hosts Sensor** option to be turned on.

```yaml
alias: "Network: Top Bandwidth Host Over 10 GB"
trigger:
  - platform: template
    value_template: >-
      {% set top = state_attr('sensor.openwrt_top_bandwidth_hosts', 'top_hosts') %}
      {{ top and top | length > 0 and top[0].total_bytes | int > 10737418240 }}
action:
  - service: notify.notify
    data:
      title: "📊 Heavy Bandwidth Consumer"
      message: >-
        {{ state_attr('sensor.openwrt_top_bandwidth_hosts', 'top_hosts')[0].hostname }}
        has used {{ state_attr('sensor.openwrt_top_bandwidth_hosts', 'top_hosts')[0].total }}
        (↓ {{ state_attr('sensor.openwrt_top_bandwidth_hosts', 'top_hosts')[0].download }}
        ↑ {{ state_attr('sensor.openwrt_top_bandwidth_hosts', 'top_hosts')[0].upload }}).
```

</details>

<details>
<summary><strong>🔁 Auto-Reconnect on High Packet Errors</strong></summary>

If the WAN interface accumulates more than 500 errors (monitored via the consolidated attributes), trigger an interface reconnect.

```yaml
alias: "Network: Reconnect on Errors"
trigger:
  - platform: template
    value_template: "{{ state_attr('sensor.openwrt_wan_rx', 'errors') | int > 500 }}"
action:
  - service: button.press
    target:
      entity_id: button.openwrt_reconnect_wan
```

</details>

<details>
<summary><strong>🚨 Notification on Public IP Change</strong></summary>

Useful for home lab users without DDNS. Get notified as soon as your router gets a new external IP address.

```yaml
alias: "Network: Public IP Changed"
trigger:
  - platform: state
    entity_id: sensor.openwrt_public_ip
action:
  - service: notify.notify
    data:
      title: "🌐 Router IP Updated"
      message: "The new public IP address is {{ trigger.to_state.state }}"
```

</details>

<details>
<summary><strong>🚨 Notification on Network Errors (WAN)</strong></summary>

```yaml
alias: "Router: Network Error Alert"
trigger:
  - platform: template
    value_template: "{{ state_attr('sensor.openwrt_wan_rx', 'errors') | int > 100 }}"
action:
  - service: notify.notify
    data:
      title: "⚠️ Network Errors Detected"
      message: >-
        More than 100 RX errors detected on WAN.
        This may indicate cable or hardware issues.
```

</details>

<details>
<summary><strong>🖥️ Wake on LAN: Wake PC via OpenWrt</strong></summary>

Wakes up your PC when you arrive home or via an input button.

```yaml
alias: "Automation: Wake Gaming PC"
trigger:
  - platform: state
    entity_id: input_button.wake_pc
action:
  - service: openwrt.wake_on_lan
    data:
      target: <YOUR_OPENWRT_ENTRY_ID>
      mac: "AA:BB:CC:DD:EE:FF"
      interface: "br-lan"
```

</details>

<details>
<summary><strong>🧠 High Resource Usage Alert (CPU/Memory)</strong></summary>

Get notified early if your router is struggling with high load, potentially preventing network outages or indicating a runaway background process.

```yaml
alias: "Router: High Resource Usage Alert"
trigger:
  - platform: numeric_state
    entity_id: sensor.openwrt_cpu_load_1m
    above: 4.0
    for:
      minutes: 5
  - platform: numeric_state
    entity_id: sensor.openwrt_memory_usage
    above: 90
    for:
      minutes: 5
action:
  - service: notify.notify
    data:
      title: "⚠️ Router Overload Warning"
      message: >-
        The OpenWrt router is experiencing sustained high resource usage!
        Trigger: {{ trigger.entity_id }} is currently at {{ trigger.to_state.state }}.
```

</details>

<details>
<summary><strong>🙋‍♂️ Guest WiFi Automation Based on Presence</strong></summary>

Automatically enable the Guest WiFi when a specific "Guest Mode" input boolean is turned on, or disable it when everyone leaves the house to improve security and reduce airtime congestion.

```yaml
alias: "WiFi: Auto-Disable Guest Network"
trigger:
  - platform: state
    entity_id: zone.home
    to: "0"  # Everyone left home
    for:
      minutes: 10
action:
  - service: switch.turn_off
    target:
      entity_id: switch.openwrt_wireless_guest
```

</details>

<details>
<summary><strong>🔁 Daily Router Reboot (Scheduled Maintenance)</strong></summary>

Some specific setups or failing modems require a daily reboot. You can easily schedule this via Home Assistant natively rather than relying on OpenWrt cronjobs.

```yaml
alias: "Router: Daily Maintenance Reboot"
trigger:
  - platform: time
    at: "04:00:00"
action:
  - service: button.press
    target:
      entity_id: button.openwrt_reboot_router
```

</details>

<details>
<summary><strong>🔐 VPN Failure Alert</strong></summary>

Get notified immediately if a specific VPN tunnel (WireGuard or OpenVPN) goes down.

```yaml
alias: "Security: VPN Tunnel Down"
trigger:
  - platform: state
    entity_id: binary_sensor.openwrt_vpn_wg0_up
    to: "off"
    for:
      seconds: 30
action:
  - service: notify.notify
    data:
      title: "🔐 VPN Outage"
      message: "VPN Interface wg0 has disconnected!"
```

</details>

<details>
<summary><strong>📡 New Device Connection Alert</strong></summary>

Use the `openwrt_new_device` event to get notified whenever a new, previously unknown device connects to your network for the first time.

```yaml
alias: "Security: New Device Detected"
trigger:
  - platform: event
    event_type: openwrt_new_device
action:
  - service: notify.notify
    data:
      title: "📡 New Device Found"
      message: "A new device with MAC {{ trigger.event.data.mac }} connected to {{ trigger.event.data.host }}."
```

</details>

<details>
<summary><strong>📦 Automatic Backup Before Update</strong></summary>

Automatically trigger a configuration backup right before a firmware update to ensure you can always restore your settings even if a flash goes wrong.

```yaml
alias: "System: Auto-Backup on Update"
trigger:
  - platform: state
    entity_id: update.openwrt_firmware
    to: "installing"
action:
  - service: openwrt.create_backup
    data:
      entry_id: <YOUR_OPENWRT_ENTRY_ID>
```

</details>

<details>
<summary><strong>📉 High Latency Notification</strong></summary>

Monitor your internet connection quality and get notified if latency increases significantly, which might indicate ISP issues or network congestion.

```yaml
alias: "Health: High WAN Latency"
trigger:
  - platform: numeric_state
    entity_id: sensor.openwrt_wan_latency
    above: 50
    for:
      minutes: 5
action:
  - service: notify.notify
    data:
      title: "📉 Network Latency Spike"
      message: "Current WAN latency is {{ states('sensor.openwrt_wan_latency') }}ms."
```

</details>

<details>
<summary><strong>🏎️ SQM Night Mode (Speed Boost)</strong></summary>

Automatically increase SQM bandwidth limits during night hours when network contention is lower.

```yaml
alias: "Network: SQM Night Speed Boost"
trigger:
  - platform: time
    at: "01:00:00"
action:
  - service: number.set_value
    target:
      entity_id: number.openwrt_sqm_eth1_download
    data:
      value: 200
  - service: number.set_value
    target:
      entity_id: number.openwrt_sqm_eth1_upload
    data:
      value: 100

---

alias: "Network: SQM Day Speed Limit"
trigger:
  - platform: time
    at: "08:00:00"
action:
  - service: number.set_value
    target:
      entity_id: number.openwrt_sqm_eth1_download
    data:
      value: 100
  - service: number.set_value
    target:
      entity_id: number.openwrt_sqm_eth1_upload
    data:
      value: 50
```

</details>

<details>
<summary><strong>⚡ WiFi Optimizer (Channel Scan)</strong></summary>

Trigger a wireless optimization scan via custom command if high latency or packet loss is detected on a wireless interface.

```yaml
alias: "WiFi: Optimize on High Latency"
trigger:
  - platform: numeric_state
    entity_id: sensor.openwrt_wan_latency
    above: 100
    for:
      minutes: 2
action:
  - service: openwrt.execute_command
    data:
      command: "wifi down && wifi up"
      entry_id: <YOUR_OPENWRT_ENTRY_ID>
```

</details>

<details>
<summary><strong>📶 Modem: SMS Notification on ISP Change</strong></summary>

If you have a dual-SIM or roaming modem, get notified when the carrier changes.

```yaml
alias: "Modem: ISP Notfier"
trigger:
  - platform: state
    entity_id: sensor.openwrt_qmodem_isp
action:
  - service: notify.notify
    data:
      title: "🌍 Modem Switched Network"
      message: "The router is now connected via {{ states('sensor.openwrt_qmodem_isp') }}."
```

</details>

## Firmware Updates

The integration provides a powerful firmware update entity that supports official OpenWrt releases, Snapshot builds, and custom repositories.

### Functionality Matrix

| Feature | LuCI RPC | Ubus (uhttpd) | SSH | Custom Repo (GitHub) |
|---------|:---:|:---:|:---:|:---:|
| **Check for Official Version** | ✅ | ✅ | ✅ | ❌ (uses repo instead) |
| **Check for Snapshot Version** | ✅ | ✅ | ✅ | ✅ (via GitHub tags) |
| **Check for Custom Repo Version** | ❌ | ❌ | ❌ | ✅ |
| **Release Notes** | ✅ | ✅ | ✅ | ✅ (GitHub Release page) |
| **Install Official Release** | ✅ | ✅ | ✅ | ❌ |
| **Install from Custom Repo** | ✅ | ✅ | ✅ | ✅ (direct download) |
| **Attended Sysupgrade (ASU)** | ✅ | ✅ | ✅ | ❌ (not needed) |
| **Automated Backups** | ✅ | ✅ | ✅ | ✅ |
| **SHA256 Checksum Verification** | ❌ | ❌ | ❌ | ✅ (if `sha256sums` asset exists) |

### Attended Sysupgrade (ASU)

Attended Sysupgrade allows you to generate and install custom firmware images tailored to your specific router and installed packages directly from the UI.

- **Requirements**: no extra package on the router. Home Assistant requests the build from the ASU server, and the router downloads the image and runs `sysupgrade`. The router therefore needs internet access and a downloader that can verify HTTPS: `curl`, `uclient-fetch` with an SSL library (for example `libustream-mbedtls` and `ca-bundle`), or `wget-ssl`. The `luci-app-attendedsysupgrade` package is not used and does not need to be installed, on any connection type.
- **Custom Repositories**: If you use a custom OpenWrt fork (e.g. GL-iNet, FriendlyWrt), you can configure a custom ASU URL and repository pattern in the integration options.

### Automated Backups

For maximum safety, the integration can automatically trigger a router configuration backup before any firmware update starts.

- **Storage**: Backups are downloaded and stored locally in your Home Assistant configuration directory under `openwrt_backups/` (or a custom path defined in the service call).
- **Cleanup**: The remote backup file on the router is automatically removed after a successful download.
- **Toggle**: This feature is enabled by default but can be disabled in the integration options.
- **Retention Policy**: To prevent disk space exhaustion, you can configure a retention policy in the integration options. By default, backups older than **30 days** are automatically pruned when a new backup is created.

### Snapshot Logic

The integration automatically detects if your router is running a `SNAPSHOT` build.

- If **SNAPSHOT** is installed: It will search for newer snapshot builds periodically.
- If **Stable** is installed: It will only search for newer stable releases.

### Custom Firmware Repositories (GitHub Releases)

If you use a **custom OpenWrt fork** that publishes firmware via **GitHub Releases** (e.g. [`AgustinLorenzo/openwrt`](https://github.com/AgustinLorenzo/openwrt), or any other community build), you can configure this integration to check for updates from that repository — **without needing a custom ASU server**.

#### How it works

1. **Configure**: In the integration options, set the **"Custom Firmware Repo"** field to the GitHub repository (e.g. `AgustinLorenzo/openwrt` or the full URL `https://github.com/AgustinLorenzo/openwrt`).
2. **Version Detection**: The integration queries the GitHub Releases API and compares the latest release tag against your router's current firmware revision hash (from `release.revision`).
3. **Asset Matching**: It automatically scans the release assets for a `sysupgrade.bin` file matching your router's **target** (e.g. `qualcommax-ipq807x`) and **board name** (e.g. `xiaomi_ax3600`). If a matching asset is found, the **Install** button is enabled.
4. **Checksum Verification**: If a `sha256sums` file is present in the release assets, the integration automatically extracts the correct checksum for your firmware file and displays it.
5. **Release Notes**: The entity links directly to the GitHub release page for full release notes.

#### Custom Firmware Pattern

For advanced users, the **"Custom Firmware Pattern"** option allows you to specify a custom regex pattern to match the correct sysupgrade binary in the release assets. This is useful if the repository uses non-standard naming conventions.

If left empty, the integration auto-generates a pattern based on your router's `target` and `board_name` — which works for most standard OpenWrt forks.

#### Important Notes

> [!NOTE]
> Custom firmware repositories use the **GitHub Releases API** (not ASU). This means:
>
> - **No custom ASU server is required** — the integration downloads directly from the GitHub release assets.
> - The repository must publish firmware as **GitHub Release assets** (`.bin` files attached to tagged releases).
> - The GitHub API has rate limits (60 requests/hour for unauthenticated requests). Firmware checks happen periodically (every 6 hours by default), so this should not be an issue.

<!-- -->

> [!WARNING]
> When a custom repo is configured, the integration will **only** check that repository for updates. Official OpenWrt release checks and ASU are disabled in this mode.

---

## ❓ Troubleshooting & FAQ

### "Access Denied" or Permission Errors

OpenWrt's `rpcd` has very strict ACLs. Even `root` is sometimes restricted via the Ubus API.

- **Solution 1**: Switch the connection method to **LuCI RPC** in the integration settings. It uses the same session as the web UI and often has more permissive defaults.
- **Solution 2**: Check `/etc/config/rpcd` on your router and ensure your user has the required scopes.
- **Solution 3**: If you recently upgraded OpenWrt, your ACL files might have been lost. See the entry below.

### Router visible, but no client devices

If only the router, radios and SSIDs appear, first check **Enable Device Tracking** and the client filters. A denied client-discovery request can leave the client list empty while Wi-Fi counts still update. See [client-discovery troubleshooting](docs/troubleshooting.md#router-visible-but-no-client-devices) and the [ubus permissions guide](docs/permissions.md).

### Why did my sensors stop working after an OpenWrt upgrade?

If you recently upgraded OpenWrt and noticed that system sensors like CPU, memory, load, or temperature are suddenly showing `0`, `unknown` or `unavailable`, or the temperature sensor is gone, it is almost certainly because your **RPC ACL rules were reset** during the upgrade.

By default, OpenWrt does not preserve the custom ACL file `/usr/share/rpcd/acl.d/homeassistant.json` during a sysupgrade unless you have manually added it to `/etc/sysupgrade.conf`.

**How to fix this:**

1.  **Check Repairs**: Look at **Settings > System > Repairs** in Home Assistant. The integration automatically detects missing permissions and offers a **"Refresh Permissions"** fix. Follow the steps and provide your router's root credentials to redeploy the ACLs.
2.  **Options Flow**: Alternatively, go to the integration in Home Assistant, click **Configure**, and check the **"Re-deploy Home Assistant User & ACLs"** option. This will recreate the user and ACL file on your router.
3.  **Manual Check**: If you set up ACLs manually, ensure the file `/usr/share/rpcd/acl.d/homeassistant.json` still exists on your router and contains the correct permissions.
4.  **Persistent Fix**: To prevent this from happening in the next upgrade, the ACL path should be added to your sysupgrade configuration. **The integration now attempts to do this automatically during user deployment**, but you can also do it manually:

    ```bash
    echo "/usr/share/rpcd/acl.d/homeassistant.json" >> /etc/sysupgrade.conf
    ```

### Restricted ubus user & wired ARP tracking

If you configure a custom restricted OpenWrt rpcd user without `file.exec` privileges:

- **Wired tracking fallback**: When `ip neigh show` is unavailable without `file.exec`, the integration falls back to reading `/proc/net/arp` via rpcd `file.read`. Because `/proc/net/arp` resolves via symlink to `/proc/<pid>/net/arp` in modern OpenWrt releases, ensure your custom rpcd ACL includes both paths:

  ```json
  "file": {
    "/proc/net/arp": ["read"],
    "/proc/[0-9]*/net/arp": ["read"]
  }
  ```

### Sensors show "Unavailable"

- Check **Settings > System > Repairs** in Home Assistant. The integration will create a repair issue if there's a specific API or package error.
- Ensure the required packages (like `iwinfo` or `uhttpd-mod-ubus`) are installed.

### How do I use the "Internet Access" switches?

The "Internet Access" switches in Home Assistant act as a toggle for the firewall. When turned off, the router creates a temporary firewall rule to drop all traffic from that specific device's MAC address. This provides simple, reliable parental control without complex VLANs.

### Why are some Signal sensors hidden?

The integration automatically hides "STA-style" sensors (Signal, Quality, Bitrate) if the WiFi interface is in **Master/AP mode**. These values only make sense when the router itself is acting as a client (Station) or Mesh node.

### Does this work with devices behind other Access Points (e.g. Unifi, TP-Link)?

**Yes, absolutely!** A common setup is an OpenWrt router (acting as the main gateway) connected to separate Access Points via LAN cable.

Even if the WiFi on your OpenWrt router is disabled, the integration can still track mobile devices (phones, tablets) connected to those external APs. It does this by monitoring two low-level system sources:

- **ARP/Neighbor Table (`ip neigh`)**: Every device that communicates with the internet or the router itself must appear in the ARP table. The integration identifies these devices and marks them as "Home" as long as they are in an active state (`REACHABLE` or `STALE`).
- **Bridge Forwarding Database (FDB)**: The router's internal bridge/switch learns which MAC address is active on which physical LAN port. This allows the integration to "see" devices even if they haven't sent a packet to the router's IP recently.

From OpenWrt's perspective, these devices will appear as **"wired"** clients, but they will be correctly tracked as individual `device_tracker` entities in Home Assistant.

### Why does it take 10 minutes for my device to show as "Away"?

If your devices are connected via a separate Access Point or Switch, the OpenWrt router doesn't "see" them disconnect. It has to wait for the internal system tables to age out:

1. **Bridge FDB aging**: Usually takes 5 minutes (300s).
2. **ARP aging**: Usually takes another 1-2 minutes to transition to `STALE` and then `FAILED`.
3. **HA Consider Home**: Home Assistant adds another 3 minutes (default) of grace period to prevent flickering.

**How to speed this up:**
In the integration **Options**, you can enable higher precision for presence detection:

- **Trust ARP 'STALE' state**: If disabled, devices that the router hasn't verified recently will be marked as "Away" immediately. This can save several minutes but might cause "flickering" if a device is idle.
- **Trust Bridge FDB**: If disabled, the integration will only rely on active ARP communication. This is the most responsive method but might miss devices that are only talking to other local devices.
- **Consider Home**: Lower this value in the options flow (e.g. to 60 seconds).

### Required MQTT Permissions

To set up and use the MQTT presence detection feature, the OpenWrt user configured in Home Assistant requires the following permissions:

-   **RPC Object `file` / Method `exec`**: Required to deploy the shell scripts, create directories, and manage services.
-   **RPC Object `hostapd.*` / Method `get_clients`**: Required by the script on the router to poll connected clients.

If you are using the `homeassistant` user created by this integration's provisioning script, all necessary permissions (including `file.exec` and access to `/etc/presence`) are automatically granted. If you use a custom user, ensure it has these ACLs configured in `/usr/share/rpcd/acl.d/`.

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

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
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

More sponsorship options: [https://fabiseitz.de/sponsor.html](https://fabiseitz.de/sponsor.html)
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
