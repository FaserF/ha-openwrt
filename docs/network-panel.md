# Network X-Ray panel

The integration adds an **OpenWrt X-Ray** entry to the Home Assistant sidebar. It is only shown to administrators. If you hide it with **Edit sidebar**, the panel is still there: open **Settings** > **Devices & services**, select **OpenWrt**, and use **OpenWrt settings** at the top of its page. The panel has three tabs.

## Overview

Every router with its status, model, firmware, CPU and memory, and a table of all connected clients (name, IP, MAC, SSID, signal and router). The filter box searches the clients.

## DHCP reservations and DNS records

These two tabs manage one router at a time. Pick it in the **Router** list at the top of the panel; the choice is kept while the panel is open. Only the router that serves DHCP and DNS has reservations and records, usually the main router. On an access point with none, the DHCP reservations tab says that the router does not serve DHCP.

Both tabs call the [actions](services.md) of the integration, so everything you can do there you can also automate. If the router refuses a change, its message is shown in the dialog and nothing is changed. A failed reload or a lost connection can leave the change saved, so the list is refreshed after every failed change too, and the message stays in the dialog. A change is refused while the router has unsaved DHCP changes, for example from an open LuCI session: save or discard them first.

### DHCP reservations

A table of the static leases with the name, MAC addresses, IP address, and whether the device is on the network right now. When the device holds a different address than its reservation, the live address is shown too. Above it you see the subnet and the dynamic pool of the router when it reports them, which helps to pick a free address. If the DHCP server is off for the `lan` interface but reservations exist (for another interface), they are listed with a note. The filter box searches names, IP addresses and MAC addresses. An address is shown as stored, so it can also be `ignore`.

- **Add reservation** asks for a name (optional), the MAC address (several, separated by commas, for a device with more than one network card) and the IP address. A MAC address that already has a reservation is refused, however you write it (with colons, dashes, dots or none): edit that reservation instead, or change it in LuCI if it is read-only. A new reservation with a name is also published as a local DNS name, as LuCI does, and an address outside every DHCP pool of the router is refused, because dnsmasq would ignore it.
- **Edit** changes the IP address and the name; the name is only sent when you change it. The MAC address is the key of a reservation and is read-only: to use another one, delete the reservation and add it again. A name can be changed but not removed, because the router keeps the stored name when none is sent.
- **Delete** asks for confirmation first. A MAC address that two reservations share (LuCI allows that for different interfaces) cannot be deleted here: remove the duplicate in LuCI.
- A host that a MAC address cannot identify (it is keyed by a DUID or only a name, or has wildcard MAC addresses) is shown as **Read-only** with the reason and a pointer to LuCI, and has no buttons.

These use [`openwrt.list_static_leases`](services.md#openwrtlist_static_leases), [`openwrt.set_static_lease`](services.md#openwrtset_static_lease) and [`openwrt.delete_static_lease`](services.md#openwrtdelete_static_lease).

### DNS records

A table of the local DNS records of the router, with a filter box and a type selector. The value column shows the address, the target, or for an `HTTPS` record its priority, target and parameters. A record that is not one of the types below is listed as `RR` with its type number and data in hex, and one whose type is not a number is listed with the text as stored.

| Type | Fields in the form |
|:--- |:--- |
| `A`, `AAAA` | Name, address |
| `CNAME` | Name, target host name |
| `HTTPS` | Name, priority, target (`.` means the name itself), ALPN (`h2` and `h3`, both on for a new record), port, IPv4 hints, IPv6 hints |
| `RR` | Name, record type number (1 to 65535, not 65: use `HTTPS` for that), data in hex |

- **Add record** refuses a record whose type and name (and type number for `RR`) already exist: edit that record instead, or change it in LuCI if it is read-only. Names are compared without regard to case or a trailing dot.
- **Edit** changes the other fields and replaces the record as a whole. The type, the name and the type number of an `RR` are the key of a record and are read-only: to change them, delete the record and add it again.
- **Delete** asks for confirmation first.
- The router refuses what would stop dnsmasq from starting or what it answers itself: a raw record of a type dnsmasq answers (such as 16), data that are an HTTPS record (use the `HTTPS` type), a record whose config line would be over 1000 characters, a `CNAME` that clashes with an address or loops. The reason is shown in the dialog.
- A record that cannot be edited here is shown as **Read-only** with the reason and a pointer to LuCI, and has no buttons. These are the `hostrecord` sections, the `address` and `dns_rr` entries of the dnsmasq options, a section with several names (one row per name) and a raw record whose type is not a number.

These use [`openwrt.list_dns_records`](services.md#openwrtlist_dns_records), [`openwrt.set_dns_record`](services.md#openwrtset_dns_record) and [`openwrt.delete_dns_record`](services.md#openwrtdelete_dns_record).
