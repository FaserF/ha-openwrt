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
| **tailscale** | Tailscale VPN Sensors (enable the VPN option) |
| **kmod-batman-adv** | Batman-adv Mesh Support (Kernel module) |
| **batctl-default** or **batctl-full** | Batman-adv Control (Required for mesh data; `batctl-tiny` cannot list originators/neighbors/gateways, so only the mesh state is shown) |
| **nlbwmon** | NLBWMon Top Bandwidth Hosts sensor (opt-in, requires `file.exec` rpcd ACL) |
