# Services

The integration provides several powerful services for advanced control.

## `openwrt.reboot`

Reboots the OpenWrt router.

- **`entry_id`**: (Optional) The config entry ID of the router to reboot.

## `openwrt.manage_service`

Manage system services (init.d) on the router.

- **`service_name`**: The name of the service (e.g., `dnsmasq`).
- **`action`**: One of `start`, `stop`, `restart`, `enable`, `disable`.

## `openwrt.execute_command`

Execute arbitrary shell commands on your router.

- **`command`**: The command to run (e.g., `/etc/init.d/uhttpd restart`).

## `openwrt.uci_get`

Read a value from the UCI configuration. Returns the value as a service response.

- **`config`**, **`section`**, **`option`**: The UCI path components.

## `openwrt.uci_set`

Modify any UCI setting and commit the change immediately.

- **`config`**, **`section`**, **`option`**, **`value`**: The target setting.

## `openwrt.wake_on_lan`

Send a Magic Packet through the router to wake up a device.

- **`mac`**: Target MAC address.
- **`interface`**: (Optional) The interface to use (e.g., `br-lan`).

## `openwrt.create_backup`

Triggers a configuration backup and returns the path to the backup file.

## `openwrt.generate_report`

Generates a Markdown system report (model, firmware, resources, top processes, recent logs) and returns it as a service response.

## `openwrt.get_system_logs`

Returns recent log lines from the router as a service response.

- **`count`**: (Optional) Number of lines to return, 1 to 1000 (default: `50`).
- **`log_type`**: (Optional) `system` (logread, default) or `kernel` (dmesg).
- **`filter`**: (Optional) Only return lines matching this regular expression (case-sensitive), e.g. `hostapd` or a lowercase MAC address. The router matches it with `grep` (a basic regular expression), `count` applies to the matching lines, and an invalid expression makes the action fail with an error.

## `openwrt.list_static_leases`

Returns the DHCP server state and the static leases (reservations) of the router as a service response. `dhcp.enabled` only says whether the router's own `lan` interface is served by dnsmasq or odhcpd; the leases are always listed, because another interface can serve DHCP while `lan` does not.

- **`config_entry_id`**: The router.

```yaml
dhcp:
  enabled: true
  subnet: 192.0.2.0/24
  pool_start: 192.0.2.100
  pool_end: 192.0.2.249
leases:
  - macs: ["aa:bb:cc:dd:ee:ff"]
    ip: 192.0.2.50
    name: nas
    dns: false
    leasetime: null # or e.g. "12h"
    editable: true # false for a host that has no (plain) MAC address, see below
    active: # the live lease for one of the MACs, or null
      ip: 192.0.2.50
      hostname: nas.lan
      expires: 1781000000 # seconds since the epoch, null for an infinite lease
```

Hosts that LuCI allows but a MAC address cannot identify (keyed by DUID or hostname, or with wildcard MAC addresses) are listed with `editable: false`. `set_static_lease` and `delete_static_lease` never match or change them, and refuse (`lease_not_editable`) a `mac` that one of them has; edit them in LuCI. `ip` is shown as stored, so it can be `ignore` or empty.

## `openwrt.set_static_lease`

Creates a static lease, or updates the one that shares a MAC address with `mac`. The MAC address is the key of a lease: changing it means deleting the lease and adding a new one. It validates the input and rejects an IP address or MAC address that belongs to another lease. Optionally returns the lease, in the shape of `list_static_leases`.

How it writes:

- It does nothing while the dhcp config has changes that are not committed, and says so (`uci revert dhcp` on the router drops them, `uci commit dhcp` keeps them). Which changes it can see depends on the connection, see [Applying changes](#applying-changes).
- A change that fails before it is saved is discarded, and so is one that is cancelled.
- Once the change is saved it reloads dnsmasq, and odhcpd first when that is the main DHCP server (`maindhcp` set), because the names of the leases are served by dnsmasq either way. A change the router rejects reloads nothing. If a reload fails, the change stays saved and the action reports it.
- A reload that did not finish (it failed, was cancelled, or the commit's answer was lost) is remembered, and the next `set_static_lease` or `delete_static_lease` does it: after its own change, or alone when it changes nothing. Deleting the entry that broke the reload is a way to recover. The memory is in Home Assistant only: reloading the integration or restarting Home Assistant forgets it, and the router then picks the change up with its next reload.
- An update that changes nothing saves nothing.

Fields:

- **`config_entry_id`**: The router.
- **`mac`**: MAC address of the device. A list sets several MAC addresses (one device with several network cards). It is always the complete set: the MAC addresses of the lease that are not in it are removed.
- **`ip`**: IPv4 address to assign. Unspecified, loopback, multicast, link-local and reserved addresses are refused, and so is an address that lies in the network of none of the router's DHCP pools, because dnsmasq ignores such a reservation. That check is skipped when a pool's network cannot be told (for example a pool on an interface that gets its address by DHCP) or the network config cannot be read, and when an update leaves the address as it is.
- **`name`**: (Optional) Hostname of the device, as LuCI takes it: dot-separated labels of letters, digits, hyphens and underscores, up to 253 characters, with no wildcard. A name dnsmasq would read as an option or an address (`ignore`, `infinite`, a lease time such as `12h` or `30`, an IPv4 address) is refused. When updating, it is kept if omitted.
- **`dns`**: (Optional) Also publish the hostname as a local DNS name. A new lease with a `name` is published unless this is `false`, as LuCI does; when updating, it is kept if omitted.
- **`leasetime`**: (Optional) Lease time in seconds, with a unit of `m`, `h`, `d` or `w` (`12h`), or `infinite`. When updating, it is kept if omitted.

## `openwrt.add_static_lease`

Deprecated: use `openwrt.set_static_lease`. It is the same action: it takes the same fields (`dns` and `leasetime` too), updates the lease that shares a MAC address in place and keeps `name`, `dns` and `leasetime` when they are omitted. It also accepts `entry_id` instead of `config_entry_id`, and logs a warning.

## `openwrt.delete_static_lease`

Deletes every static lease that has one of the given MAC addresses. A MAC address without a lease does nothing, and a MAC address that two leases share (LuCI allows it for different interfaces) is refused, because it is not clear which to delete. Like `set_static_lease`, it does not run while the dhcp config has uncommitted changes, and it reloads the DHCP server afterwards in the same way.

- **`config_entry_id`**: The router (the deprecated `entry_id` is still accepted).
- **`mac`**: MAC address of the device. A list deletes the leases of all its addresses.

These four actions are only available to administrators.

### Applying changes

- Every write that changes the config restarts dnsmasq, as LuCI's Save and Apply does. On the tested router DNS and DHCP are unavailable for about 3 to 5 seconds. A call that repeats the stored values changes nothing and reloads nothing.
- Uncommitted changes in the dhcp config are refused, but what the integration can see depends on the connection. Over ubus, uncommitted changes belong to the rpcd session that made them: the integration sees only what its own interrupted write left behind, not changes staged from a shell and not the unsaved edits of an open LuCI page, and a LuCI page does not see the integration's either. Over SSH and LuCI RPC the staging area (`/tmp/.uci`) is shared, so changes staged from a shell or by another client are refused too.

### What was tested

On a real router, with OpenWrt 25.12.6 and dnsmasq 2.93 over ubus HTTP. The case where odhcpd is the main DHCP server and the SSH and LuCI RPC connections have not been tried on a real router.
