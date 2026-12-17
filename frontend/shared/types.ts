export interface HassLike {
  callWS<T = unknown>(msg: Record<string, unknown>): Promise<T>;
  callService?(domain: string, service: string, data?: Record<string, unknown>): Promise<unknown>;
  states?: Record<string, { state: string; attributes: Record<string, unknown> }>;
}

export interface RouterNode {
  entry_id: string;
  host: string;
  model: string;
  firmware: string;
  uptime: number;
  cpu_load: number;
  mem_pct: number;
  online: boolean;
  client_count: number;
}

export interface ClientNode {
  mac: string;
  ip: string;
  hostname: string;
  ssid: string;
  signal: number | null;
  router_host: string;
}

export interface XraySnapshot {
  routers: RouterNode[];
  clients: ClientNode[];
}

/** A reservation is identified by its MAC addresses; the router has no stable section id. */
export interface StaticLease {
  macs: string[];
  /** As stored, so it can also be `ignore` or empty. */
  ip: string;
  name: string;
  /** False for a host a MAC address cannot identify (DUID, name only, wildcard MACs): edit it in LuCI. */
  editable: boolean;
  dns: boolean;
  leasetime: string | null;
  active: { ip: string; expires: number | null } | null;
}

export interface StaticLeases {
  dhcp: { enabled: boolean; subnet: string | null; pool_start: string | null; pool_end: string | null };
  leases: StaticLease[];
}

export type DnsType = "A" | "AAAA" | "CNAME" | "HTTPS" | "RR";

/** One record, identified by (type, name) and, for RR, rrnumber. Only the fields of its `type` are present. */
export interface DnsRecord {
  source: "section" | "list_option";
  editable: boolean;
  type: DnsType;
  name: string;
  address?: string;
  target?: string;
  priority?: number;
  alpn?: string[];
  port?: number | null;
  ipv4hint?: string[];
  ipv6hint?: string[];
  /** A string for a raw record whose type is not a number, listed as stored (read-only). */
  rrnumber?: number | string;
  hexdata?: string;
}
