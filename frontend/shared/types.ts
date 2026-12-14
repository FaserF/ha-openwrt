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
