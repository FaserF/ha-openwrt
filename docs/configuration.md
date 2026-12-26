# Configuration

> 🛡️ **Security Note**: Before configuring the integration, please read our [Security Best Practices](https://github.com/FaserF/ha-openwrt/blob/main/SECURITY.md) regarding dedicated accounts, restricting permissions, and connection methods. Using `root` is supported but not recommended.

Adding your OpenWrt router is entirely done via the UI. **No YAML configuration is required.**

1. Navigate to **Settings > Devices & Services** in Home Assistant.
2. Click **Add Integration** and search for **OpenWrt**.
3. Follow the guided setup:
    - Select your connection method: **Ubus (HTTP/HTTPS)** is highly recommended for full sensor, device tracking, and service control support.
    - Enter your router's IP/Hostname and credentials (Username + Password for Ubus/LuCI/SSH, or an API Bearer Token for **uapi**).
    - For Ubus, ensure the `uhttpd-mod-ubus` package is installed on your router.
    - For **uapi**, ensure the `uapi` package (`>= 4.x`) is installed on your router and mint a scoped token via `uapi-token create --name homeassistant --scope '*:ro' --scope 'wireless:rw' --scope 'firewall:rw' --scope 'sqm:rw' --scope 'packages:rw'`.
    - **Account Provisioning**: If connecting as `root`, the integration can create a dedicated `homeassistant` user with separate credentials and configure its ACLs. The provisioned account can execute shell commands as root; it is not a restricted or read-only account. Its password is shown once; if it is lost, see [Lost the password of the `homeassistant` account](troubleshooting.md#lost-the-password-of-the-homeassistant-account).
    - **Connection Diagnostics**: If setup fails, a detailed diagnostic report will be displayed to help you identify the cause (e.g. firewall blocking, missing packages, or incorrect ACLs).

## Supported Connection Methods

| Feature | **Ubus (Recommended)** | **uapi (REST API)** | **LuCI RPC** | **SSH** |
|:--- |:---:|:---:|:---:|:---:|
| **Performance** | 🚀 Very Fast | 🚀 Very Fast | 🚄 Fast | 🐌 Slow |
| **Ease of Setup** | ✅ Easy | ✅ Easy (Bearer Token) | ✅ Easy | ⚠️ Complex |
| **Permissions** | ACLs; shell grants allow root-level execution | 🔐 Scoped Bearer Tokens | 🔓 Permissive | 👑 Full (Root) |
| **Reliability** | ✅ High | ✅ High | ✅ High | ⚠️ Moderate |
| **Device Tracking** | ✅ Instant | ⚠️ DHCP leases only (no ARP/station list) | ✅ Instant | ✅ Fast |
| **Backups/Update** | ✅ Full | ❌ Not supported by uapi | ✅ Full | ❌ Limited |

### 🔑 Which method should I choose?

1. **Ubus (HTTP/HTTPS) (Recommended)**: The gold standard. Provides full sensor coverage, instant ARP/Wi-Fi device tracking, reboot, backups, and service control.
2. **uapi (REST API)**: Modern token-authenticated REST API (`openwrt-iac/uapi`, `/api/v4`). Ideal if you already use `uapi` for Infrastructure-as-Code and want scoped Bearer token auth without `rpcd` passwords, though `uapi` does not expose ARP neighbors, per-client Wi-Fi station lists, reboot, shell commands, or backups.
3. **LuCI RPC**: The perfect fallback. If Ubus is giving you "Access Denied" errors (common on newer OpenWrt SNAPSHOTs or restricted firmware), **switch to LuCI RPC**. It often has more permissive default access to system sensors like temperature and client lists.
4. **SSH**: Use only if HTTP/HTTPS is not possible or if you need to bypass all RPC restrictions entirely. Note that SSH causes higher CPU load on the router during polling.

### ⚠️ Known Ubus Limitations

When using the **Ubus** connection method, some sensors may be unavailable (showing as 0 or missing) depending on your OpenWrt version and RPC ACL configuration:

- **CPU Usage**: Many OpenWrt releases do not expose CPU statistics directly via Ubus. The integration attempts to read `/proc/stat`, but this is often restricted by default `rpcd` ACLs. If CPU usage stays at 0%, this is likely a permission limitation.
- **System Temperature**: Access to thermal data (e.g., `/sys/class/thermal/...`) is frequently restricted via Ubus. If the temperature sensor is missing, these restrictions are the usual cause. Boards without a thermal sensor, such as many MT7621 routers, never get one.
- **Disk/Storage Usage**: Similar to CPU/Temp, detailed filesystem info might be restricted.

**Check the ACLs first**: Both the ubus method and the requested file path must be authorized. See the [permissions guide](permissions.md) for `/proc/stat`, thermal paths and symlink targets before changing connection methods.

## Required Permissions

For ubus accounts, see the [permissions guide](permissions.md) and [example ACL](https://github.com/FaserF/ha-openwrt/blob/main/docs/examples/ubus-acl.json) for method, UCI configuration and file-path grants. The full-feature example includes root-equivalent shell execution; choose permissions for the features you intend to use.

The integration uses the following subsystems:

| Subsystem | Description | Write Permission Required for |
|-----------|-------------|-------------------------------|
| **System** | Read router info, stats (Hostname, Load, Memory, Temp, Storage) | Rebooting router, sysupgrade, backups |
| **Network** | Read interfaces, bytes/packets counters, speeds | Toggling & reconnecting interfaces |
| **Wireless** | Read WiFi radios, SSIDs, signal levels, client lists | Toggling radios/SSIDs, WPS control |
| **Firewall** | Read firewall rules & port forwards | Toggling rules/forwards, Parental Control (Device Blocking) |
| **Devices** | Read DHCP Leases, ARP/Neighbor table (Connected devices) | Wake on LAN, Kicking wireless clients |
| **VPN** | Read WireGuard, OpenVPN & Tailscale status (Tailscale via `tailscale status --json`, requires `file.exec` for `/bin/sh`) | - |
| **UPnP** | Read active UPnP/NAT-PMP port mappings | - |
| **SQM** | Read SQM instance status | Toggling SQM, Changing bandwidth limits |
| **Services** | Read active system services (OpenVPN, AdGuard, etc.) | Toggling & restarting services |
| **LEDs** | Read current state of router LEDs | Toggling LEDs, changing brightness |
| **MWAN3** | Read Multi-WAN load balancing status (with ubus: the `mwan3.status` call) | - |
| **MQTT Presence** | Automatic deployment of presence scripts | Deploying/Updating scripts (requires `file.exec`) |
| **NLBWMon** | Top Bandwidth Hosts sensor — reads per-host traffic via `nlbw` CLI (requires `file.exec` for `/usr/sbin/nlbw`) | - |

During setup, the integration will check your user's permissions and display a summary of available features.

## Required Packages

Some features require additional OpenWrt packages to be installed on your router. During setup, the integration will check if these are installed.

| Package | Missing Features |
|---------|------------------|
| **sqm-scripts** | SQM QoS Settings (Limits, Toggles) |
| **mwan3** | MWAN3 Sensors (Load balancing status) |
| **iwinfo** | Enhanced WiFi Info (Bitrate, detailed signal diagnostics) |
| **etherwake** | Wake on LAN functionality |
| **wireguard-tools** | WireGuard VPN Sensors |
| **openvpn** | OpenVPN Sensors |
| **tailscale** | Tailscale VPN Sensors and Control Buttons (enable the VPN option) |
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

## Options Flow

After configuration, click **Configure** on the integration page to adjust performance and tracking behavior.

### Device Tracking Settings Explained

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

### Other Options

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

### Syslog and NetFlow Receivers

The router can send its log and its traffic data to Home Assistant by itself, so that events arrive at once instead of with the next poll. Both receivers are off by default. They use [aio-syslog-netflow](https://github.com/johnnyh1975/aio-syslog-netflow).

| Option | Default | Effect |
|:--- |:--- |:--- |
| **Enable UDP Syslog Push Receiver** | off | Fires `openwrt_syslog_event` for lines that mean something, see below. |
| **UDP Syslog Port** | 5514 | |
| **Fire an Event for Every Syslog Line** | off | Also fires `openwrt_syslog_received` for each line. The recorder stores every event, so exclude this one there if the router logs a lot. |
| **Enable NetFlow/IPFIX Push Receiver** | off | Fires `openwrt_netflow_summary` once a minute with `flows`, `packets`, `bytes`, `missing_flows` and `protocols`. Needs an exporter such as `softflowd` on the router. |
| **UDP NetFlow/IPFIX Port** | 2055 | |

- **Several routers can use the same port.** Each entry only receives the messages of its own router, and other integrations that use the library can share the port too. If something else holds the port, a repair issue says so.
- **Only the configured router is accepted**, by the address or host name of its entry. A router that sends from another of its addresses is not heard.
- **NetFlow records with running totals are left out** of the summary. Some IPFIX exporters send the bytes since a flow began instead of the bytes since the last record, which must not be added up.
- **UDP senders can be forged.** Treat an event as a hint, not as proof.

To send the log, on the router (or in LuCI under **System > System > Logging**):

```sh
uci set system.@system[0].log_ip='192.0.2.10'   # Home Assistant
uci set system.@system[0].log_port='5514'
uci set system.@system[0].log_proto='udp'
uci commit system
service log restart
```

`openwrt_syslog_event` has a `type`, and `state` and `previous_state` where something changes between two states. Depending on the line it also has `client_mac`, `client_ip`, `client_name`, `interface`, `user`, `src_ip` and others, and always the `message` itself.

| `type` | Meaning |
|:--- |:--- |
| `wifi_client` | A Wi-Fi client is `connected` or `disconnected`, per radio |
| `dhcp_lease` | A client got a new address, which is the `state` |
| `ssh_login`, `ssh_login_failed`, `web_login`, `web_login_failed` | A login over SSH or in LuCI, or a refused one |
| `interface_status`, `wan_status` | A network, or an internet connection of mwan3, is `up` or `down` |
| `denied_traffic` | An address had 20 packets refused by the firewall within a minute |
| `address_blocked` | banIP blocked an address |
| `vpn_tunnel`, `vpn_login_failed` | OpenVPN and strongSwan |
| `radar_detected`, `out_of_memory` | A radio has to change its channel; the router ran out of memory |
