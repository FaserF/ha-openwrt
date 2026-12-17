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

Returns the DHCP server state and the static leases (reservations) of the router as a service response. Only the router that serves DHCP has any: on an access point `dhcp.enabled` is `false` and `leases` is empty.

- **`config_entry_id`**: The router.

```yaml
dhcp:
  enabled: true
  subnet: 192.0.2.0/24
  pool_start: 192.0.2.100
  pool_end: 192.0.2.249
leases:
  - id: cfg0e2a1b # use it as `id` in the other actions
    macs: ["aa:bb:cc:dd:ee:ff"]
    ip: 192.0.2.50
    hostname: nas
    dns: false
    leasetime: null # or e.g. "12h"
    active: # the live lease for one of the MACs, or null
      ip: 192.0.2.50
      hostname: nas.lan
      expires: 1781000000
```

## `openwrt.set_static_lease`

Creates a static lease, or updates one: the lease with the given `id`, otherwise the one that shares a MAC address. It validates the input, rejects an IP address or MAC address that belongs to another lease, and reloads dnsmasq once the change is saved. A change that fails before it is saved is discarded. Optionally returns the lease, in the shape of `list_static_leases`.

- **`config_entry_id`**: The router.
- **`mac`**: MAC address of the device. A list sets several MAC addresses (one device with several network cards) and replaces the stored ones. A single MAC address that already belongs to the lease keeps its other MAC addresses.
- **`ip`**: IPv4 address to assign.
- **`name`**: (Optional) Hostname of the device. When updating, it is kept if omitted.
- **`id`**: (Optional) ID of the lease to update, as `list_static_leases` returns it.
- **`dns`**: (Optional) Also publish the hostname as a local DNS name. When updating, it is kept if omitted.
- **`leasetime`**: (Optional) Lease time in seconds, with a unit of `m`, `h`, `d` or `w` (`12h`), or `infinite`. When updating, it is kept if omitted.

## `openwrt.add_static_lease`

Deprecated: use `openwrt.set_static_lease`, which takes the same fields. It still works, accepts `entry_id` instead of `config_entry_id`, and logs a warning.

## `openwrt.delete_static_lease`

Deletes the static lease with the given `id`, or every static lease that has the given MAC address. Without a matching lease, a MAC address does nothing and an unknown `id` is an error.

- **`config_entry_id`**: The router (the deprecated `entry_id` is still accepted).
- **`mac`**: MAC address of the device. Give this or `id`.
- **`id`**: ID of the lease, as `list_static_leases` returns it. Give this or `mac`.

These four actions are only available to administrators.

## `openwrt.list_dns_records`

Returns the local DNS records of the router as a service response: the `domain` (A and AAAA), `cname` and `dnsrr` sections of the dnsmasq config, and the `dns_rr` entries of the dnsmasq options. An access point without dnsmasq has none.

- **`config_entry_id`**: The router.

```yaml
records:
  - source: section # or `list_option` for a dns_rr entry in the dnsmasq options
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
    target: . # a dot is the name itself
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

An `HTTPS` record is a `dnsrr` of type 65 whose data holds nothing but `alpn`, `port`, `ipv4hint` and `ipv6hint`, so you never read or write hex. A type 65 record with anything else, and every other `dnsrr`, is listed as `RR` with its number and data, so nothing is hidden. A `domain` section with several names is listed as one record that is not editable.

## `openwrt.set_dns_record`

Creates a DNS record, or updates the first one with the same `type` and `name` (and `rrnumber` for a raw `RR`). An update replaces all the fields of that record and keeps the form the name is stored in. To change the type or the name, delete the record and add a new one. After the change is saved, dnsmasq reloads; a change that fails before it is saved is discarded. Optionally returns the record, in the shape of `list_dns_records`.

The fields depend on the `type`:

- **`config_entry_id`**: The router.
- **`type`**: `A`, `AAAA`, `CNAME`, `HTTPS` or `RR`.
- **`name`**: The DNS name: labels of letters, digits, hyphens and underscores, up to 63 characters each and 253 in all.
- **`address`**: `A` and `AAAA`: an IPv4 or IPv6 address.
- **`target`**: `CNAME`: the name it points to. `HTTPS`: the target name, `.` (the default) for the name itself.
- **`priority`**: `HTTPS`: 0 to 65535, default 1.
- **`alpn`**, **`ipv4hint`**, **`ipv6hint`**: `HTTPS`: lists, all optional.
- **`port`**: `HTTPS`: 1 to 65535, optional.
- **`rrnumber`**, **`hexdata`**: `RR`: the record type number (1 to 65535) and its data as hexadecimal digits in pairs (colons and spaces are ignored).

Besides the format of every field, the action refuses what would stop dnsmasq from starting, because OpenWrt does not check the config before it reloads dnsmasq: a `CNAME` and an `A` or `AAAA` record with the same name, a `CNAME` loop (including one pointing at itself), and a raw `RR` of a type dnsmasq answers itself (1, 2, 5, 6, 12, 15, 16, 28 and 33). It cannot see names that come from static leases or `/etc/hosts`.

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

Deletes every record with the given `type` and `name` (and `rrnumber` for a raw `RR`). It is an error when there is none, or when the only ones are not editable.

- **`config_entry_id`**: The router.
- **`type`**: `A`, `AAAA`, `CNAME`, `HTTPS` or `RR`.
- **`name`**: The DNS name of the record.
- **`rrnumber`**: `RR`: the record type number.

These three actions are only available to administrators.
