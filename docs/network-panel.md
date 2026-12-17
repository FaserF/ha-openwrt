# Network X-Ray panel

The integration adds an **OpenWrt X-Ray** entry to the Home Assistant sidebar. It is only shown to administrators. The panel has three tabs.

## Overview

Every router with its status, model, firmware, CPU and memory, and a table of all connected clients (name, IP, MAC, SSID, signal and router). The filter box searches the clients.

## DHCP reservations and DNS records

These two tabs manage one router at a time. Pick it in the **Router** list at the top of the panel; the choice is kept while the panel is open. Only the router that serves DHCP and DNS has reservations and records, usually the main router. On an access point the DHCP reservations tab says that the router does not serve DHCP.

Both tabs call the [actions](services.md) of the integration, so everything you can do there you can also automate. If an action fails, its message is shown in the dialog and nothing is changed. A change is refused while the router has unsaved DHCP changes, for example from an open LuCI session: save or discard them first.

### DHCP reservations

A table of the static leases with the name, MAC addresses, IP address, and whether the device is on the network right now. When the device holds a different address than its reservation, the live address is shown too. Above it you see the subnet and the dynamic pool of the router, which helps to pick a free address. The filter box searches names, IP addresses and MAC addresses.

- **Add reservation** asks for a name (optional), the MAC address (several, separated by commas, for a device with more than one network card) and the IP address. A MAC address that already has a reservation is refused: edit that reservation instead.
- **Edit** changes the IP address and the name. The MAC address is the key of a reservation and is read-only: to use another one, delete the reservation and add it again. A name can be changed but not removed, because the router keeps the stored name when none is sent.
- **Delete** asks for confirmation first.

These use [`openwrt.list_static_leases`](services.md#openwrtlist_static_leases), [`openwrt.set_static_lease`](services.md#openwrtset_static_lease) and [`openwrt.delete_static_lease`](services.md#openwrtdelete_static_lease).

### DNS records

A table of the local DNS records of the router, with a filter box and a type selector. The value column shows the address, the target, or for an `HTTPS` record its priority, target and parameters. A record that is not one of the types below is listed as `RR` with its type number and data in hex.

| Type | Fields in the form |
|:--- |:--- |
| `A`, `AAAA` | Name, address |
| `CNAME` | Name, target host name |
| `HTTPS` | Name, priority, target (`.` means the name itself), ALPN (`h2` and `h3`, both on for a new record), port, IPv4 hints, IPv6 hints |
| `RR` | Name, record type number, data in hex |

- **Add record** refuses a record whose type and name (and type number for `RR`) already exist: edit that record instead. Names are compared without regard to case or a trailing dot.
- **Edit** changes the other fields and replaces the record as a whole. The type, the name and the type number of an `RR` are the key of a record and are read-only: to change them, delete the record and add it again.
- **Delete** asks for confirmation first.
- A record that cannot be edited here is shown with **Read-only: edit in LuCI** and has no buttons. These are the entries of the `dns_rr` option of dnsmasq and a `domain` section that holds several names.

These use [`openwrt.list_dns_records`](services.md#openwrtlist_dns_records), [`openwrt.set_dns_record`](services.md#openwrtset_dns_record) and [`openwrt.delete_dns_record`](services.md#openwrtdelete_dns_record).
