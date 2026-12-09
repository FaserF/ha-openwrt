# Device Tracking

## Settings Explained

You can control how the integration handles network clients (PCs, phones, IoT devices). These settings help you balance detail vs. dashboard clutter.

| Option | Effect when **ON** | Effect when **OFF** |
|:--- |:--- |:--- |
| **Track network clients** | Creates individual `device_tracker` entities, signal sensors, and control switches (WoL, Internet Access) for every device. | **No individual device entities** are created. Recommended for large networks to prevent Home Assistant database bloat. MQTT presence detection is turned off too, and its scripts are removed from the router, since it only feeds the device trackers. |
| **Include wired devices** | Tracks every device in the ARP/Neighbor table, including wired PCs and servers. | **Only WiFi clients** are tracked. Ideal if you only care about mobile presence detection. |
| **Force Wireless MACs** | Manually flags specific MAC addresses as **wireless**. | Use this if your devices are behind a **third-party Access Point (e.g. UniFi)**. These devices often appear as "wired" to the main router, which causes them to stay "home" indefinitely due to stale ARP entries. Flagging them as wireless ensures they are correctly marked "away" when they roam off the network. |

> [!CAUTION]
> **Random MAC Limitation**: The "Ignore devices with randomized MAC addresses" option only works for the native device tracking platform. If you enable **MQTT Presence Detection**, the third-party scripts on the router will continue to report all clients, including those with randomized MACs.

<!-- -->

> [!TIP]
> **Summary Sensors stay active!** Even if you disable "Track network clients", the **Connected Clients** and **Wireless Clients** sensors will always show the correct total count of active devices on your network.

## MQTT Presence Detection

When you enable **MQTT Presence Detection**, the integration deploys scripts that make the router publish Wi-Fi join and leave events to your MQTT broker. Home Assistant's [MQTT integration](https://www.home-assistant.io/integrations/mqtt/) must be set up first.

The form fills in the broker for you. It uses the broker from the MQTT integration, and when that broker only runs on the Home Assistant machine (the Mosquitto broker app, or `localhost`), it uses Home Assistant's address as the router sees it. Change it if the router has to reach the broker some other way.

**MQTT login:**

- **Mosquitto broker app**: leave username and password empty. The integration then creates a Home Assistant user for each router, named "OpenWrt MQTT presence (_router_)", which the Mosquitto app accepts as an MQTT login. The user is not an administrator, belongs to no group, can access no entities, and can only log in from your local network. You don't need to write its password down. Home Assistant keeps it, writes it to the router, and recreates the user on startup if it was deleted.
    - **Re-deploy MQTT Presence Scripts** in the options gives the login a new password.
    - Disabling MQTT presence, removing the router, or entering your own login deletes that user.
    - The Mosquitto app caches logins, so a deleted login or old password can keep working for up to about 10 minutes.
- **Any other broker**: Home Assistant can't create logins there. Enter a username and password the broker accepts, or leave both empty if it allows anonymous clients.

When you enter your own login, the options show its saved password as a placeholder, never the password itself. Leave the placeholder to keep the password, or type a new one.

During deployment the router's health check connects to the broker with the login, so a wrong address or login fails the setup instead of silently losing events.

## Other Options

- **Update Interval**: How frequently to poll data (default 30s). Adjust based on your router's performance.
- **Consider Home**: Set the grace period (in seconds) for device presence detection (prevents devices from switching to "Away" during brief sleep cycles). Default is 180s.
- **DHCP Software**:
    - `Auto-detect`: Best for most users.
    - `dnsmasq`: Uses `/tmp/dhcp.leases`.
    - `odhcpd`: Uses `ubus call dhcp ipv4leases`.
    - `none`: Disables dynamic IP/hostname resolution to save resources.
- **Enable NLBWMon Top Hosts Sensor** (default: off): When enabled, creates a sensor that ranks the top 5 bandwidth-consuming hosts using the `nlbw` CLI. Requires `nlbwmon` to be installed on the router and `file.exec` rpcd permission for `/usr/sbin/nlbw`. The integration automatically checks for availability at startup and skips entity creation if the binary is not found.
