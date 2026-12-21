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

## `openwrt.list_dns_records`

Returns the local DNS records of the router as a service response: the `domain` (A and AAAA), `cname` and `dnsrr` sections of the dnsmasq config, which can be edited, and, read-only (`editable: false`), the `hostrecord` sections and the `address` entries of the dnsmasq options. An access point without dnsmasq has none. OpenWrt reads `dnsrr` sections from release 24.10 on: on an older one, an `HTTPS` or raw `RR` record is accepted and saved but never served.

- **`config_entry_id`**: The router.

```yaml
records:
  - source: section # or `list_option` for an address entry in the dnsmasq options
    editable: true # false: edit it in LuCI
    type: A # A, AAAA, CNAME, HTTPS or RR
    name: nas.example.com
    address: 192.0.2.10
  - source: section
    editable: true
    type: CNAME
    name: files.example.com
    target: nas.example.com
  - source: section
    editable: true
    type: HTTPS
    name: www.example.com
    priority: 1
    target: . # a dot is the name itself, with a priority of 1 or more
    alpn: [h2, h3]
    port: null
    ipv4hint: [192.0.2.10]
    ipv6hint: []
  - source: section
    editable: true
    type: RR
    name: raw.example.com
    rrnumber: 99
    hexdata: 0a0b0c
```

A record is identified by its `type` and `name`, and a raw `RR` also by its `rrnumber`. Names compare in lowercase and ignore a trailing dot. There is no record ID: the router names these sections by their position in the file, so a name given out earlier can point at another section after any other change.

An `HTTPS` record is a `dnsrr` of type 65 whose data holds nothing but `alpn`, `port`, `ipv4hint` and `ipv6hint`, so you never read or write hex. A type 65 record with anything else (`mandatory`, `no-default-alpn`, `ech` or another parameter, or an alias with a dot as its target or with parameters), and every other `dnsrr`, is listed as `RR` with its number and data, so nothing is hidden; those can only be edited as hex. A section or entry with several names or addresses is listed as one record for each name and address, none of them editable; so is a `dnsrr` whose type is not a number, with the values as stored. An `address` entry that blocks a name, with no address, is not listed.

## `openwrt.set_dns_record`

Creates a DNS record, or updates the first one with the same `type` and `name` (and `rrnumber` for a raw `RR`). An update replaces all the fields of that record and keeps the form the name is stored in. To change the type or the name, delete the record and add a new one. After the change is saved, dnsmasq reloads (it serves DNS even when odhcpd is the main DHCP server); a change that fails before it is saved is discarded, and an update that changes nothing saves nothing. If the reload fails, the change stays saved and the action reports it; the next DNS or static lease action, even one that changes nothing, reloads first. Like the static lease actions, it does not write while the router has unsaved DHCP changes, for example from an open LuCI session: save or discard them first. Optionally returns the record, in the shape of `list_dns_records`; a record as that action returns it, with its `source` and `editable` and a `port` of `null`, is accepted back unchanged. A name that is also a record that cannot be edited (a `hostrecord`, an `address` entry, or one of several names) is refused.

The fields depend on the `type`:

- **`config_entry_id`**: The router.
- **`type`**: `A`, `AAAA`, `CNAME`, `HTTPS` or `RR`.
- **`name`**: The DNS name: labels of letters, digits, hyphens and underscores, up to 63 characters each and 253 in all.
- **`address`**: `A` and `AAAA`: an IPv4 or IPv6 address.
- **`target`**: `CNAME`: the name it points to. `HTTPS`: the target name. `.` (the default) means the name itself, and is only allowed with a priority of 1 or more.
- **`priority`**: `HTTPS`: 1 to 65535 for a service (default 1, the lowest is tried first), or 0 for an alias. An alias needs a target other than `.` and no `alpn`, `port` or hints, which clients ignore in alias mode (RFC 9460).
- **`alpn`**, **`ipv4hint`**, **`ipv6hint`**: `HTTPS`: lists, all optional. List each protocol as its own item (`h2`, `h3`): a comma is refused.
- **`port`**: `HTTPS`: 1 to 65535, optional.
- **`rrnumber`**, **`hexdata`**: `RR`: the record type number (1 to 65535) and its data as hexadecimal digits in pairs (colons and spaces are ignored); the data can be empty. Data that are an HTTPS record (type 65) are refused: use the `HTTPS` type.

A record of type `HTTPS` or `RR` is written as one `--dns-rr=name,number,hex` line of the dnsmasq config, and dnsmasq cannot read a line of more than about 1024 characters: a longer one makes it fail to start, and OpenWrt does not check the config before it reloads dnsmasq. So the action refuses a record whose line, counted as `--dns-rr=name,number,hex`, is over 1000 characters.

Three more rules are input policy, not protection: a name cannot be both a `CNAME` and an `A` or `AAAA` record, a `CNAME` cannot lead back to itself (a loop, including a `CNAME` that points at itself), and a raw `RR` cannot have a type dnsmasq answers itself (1, 2, 5, 6, 12, 15, 16, 28 and 33). They look at all the records listed, and cannot see names that come from static leases or `/etc/hosts`.

```yaml
action: openwrt.set_dns_record
data:
  config_entry_id: 1234567890abcdef1234567890abcdef
  type: HTTPS
  name: www.example.com
  target: .
  alpn: [h2, h3]
  ipv4hint: [192.0.2.10]
```

## `openwrt.delete_dns_record`

Deletes every record with the given `type` and `name` (and `rrnumber` for a raw `RR`). A record that does not exist is ignored. When the key also matches a record that cannot be edited (a `hostrecord`, an `address` entry, or one of several names), it is an error and nothing is removed. Like `set_dns_record`, it does not run while the router has unsaved DHCP changes.

- **`config_entry_id`**: The router.
- **`type`**: `A`, `AAAA`, `CNAME`, `HTTPS` or `RR`.
- **`name`**: The DNS name of the record.
- **`rrnumber`**: `RR`: the record type number.

These three actions are only available to administrators.

### Tested on a real router

A, HTTPS, raw and CNAME records were written, answered by dnsmasq and deleted on OpenWrt 25.12.6 with dnsmasq 2.93 over ubus HTTP. Every write restarts dnsmasq, as described under Applying changes.
