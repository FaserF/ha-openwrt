export interface RouterCapabilities {
  read_system: boolean;
  write_system: boolean;
  read_network: boolean;
  read_wireless: boolean;
  write_wireless: boolean;
  read_devices: boolean;
  read_services: boolean;
  write_services: boolean;
}

export interface RouterNode {
  entry_id: string;
  name?: string;
  host: string;
  raw_host?: string;
  model: string | null;
  board_name?: string | null;
  firmware: string | null;
  kernel_version?: string | null;
  architecture?: string | null;
  uptime: number | null;
  cpu_load: number | null;
  load_1m?: number | null;
  load_5m?: number | null;
  load_15m?: number | null;
  mem_pct: number | null;
  mem_total?: number | null;
  mem_used?: number | null;
  mem_free?: number | null;
  temperature?: number | null;
  conntrack_count?: number | null;
  conntrack_max?: number | null;
  online: boolean;
  last_update_success?: boolean;
  client_count: number;
  capabilities?: RouterCapabilities;
}

export interface ClientNode {
  mac: string;
  ip: string;
  hostname: string;
  ssid: string;
  band?: string;
  interface?: string;
  is_wireless?: boolean;
  signal: number | null;
  rx_rate?: number | null;
  tx_rate?: number | null;
  rx_bytes?: number | null;
  tx_bytes?: number | null;
  connection_info?: string;
  router_host: string;
  entry_id?: string;
  source?: "station" | "lease" | "neighbor";
}

export interface WifiNode {
  entry_id: string;
  router_host: string;
  name: string;
  ssid: string;
  band: string;
  channel: number | null;
  width: string;
  encryption: string;
  clients_count: number | null;
  up: boolean;
  enabled: boolean;
  radio: string;
  radio_enabled: boolean;
  txpower: number | null;
  htmode: string;
  standard: string;
}

export interface InterfaceNode {
  entry_id: string;
  router_host: string;
  name: string;
  up: boolean;
  ipv4: string;
  ipv6: string;
  rx_bytes: number | null;
  tx_bytes: number | null;
  rx_rate: number | null;
  tx_rate: number | null;
}

export interface ServiceNode {
  entry_id: string;
  router_host: string;
  name: string;
  running: boolean;
  enabled: boolean;
}

export interface XraySnapshot {
  routers: RouterNode[];
  clients: ClientNode[];
  wireless?: WifiNode[];
  interfaces?: InterfaceNode[];
  services?: ServiceNode[];
}
