import type { TemplateResult } from "lit";
import type { nothing } from "lit";
import type { HaStatusTone } from "../primitives";

export type { HaStatusTone };

export interface HaStateObj {
  entity_id: string;
  state: string;
  attributes: Record<string, any>;
  last_changed?: string;
  last_updated?: string;
}

export interface HaEntityRegistryEntry {
  entity_id: string;
  platform: string;
  device_id?: string | null;
  config_entry_id?: string | null;
  disabled_by?: string | null;
  name?: string | null;
  original_name?: string | null;
  icon?: string | null;
}

export interface HaDeviceRegistryEntry {
  id: string;
  name?: string | null;
  name_by_user?: string | null;
  manufacturer?: string | null;
  model?: string | null;
  sw_version?: string | null;
  hw_version?: string | null;
  area_id?: string | null;
  identifiers?: Array<[string, string]>;
}

export interface OverviewHassApi {
  states?: Record<string, HaStateObj>;
  callWS?: <T = unknown>(msg: Record<string, unknown>) => Promise<T>;
  callService?: (domain: string, service: string, data?: Record<string, unknown>) => Promise<unknown>;
  callApi?: <T = unknown>(method: string, path: string, data?: Record<string, unknown>) => Promise<T>;
}

export interface AutoOverviewState {
  loading?: boolean;
  error?: string;
  entities: HaEntityRegistryEntry[];
  devices: Record<string, HaDeviceRegistryEntry>;
  query: string;
  platformFilter: string;
  onlyIssues?: boolean;
  expandedEntityIds: Record<string, boolean>;
  busyEntityId?: string;
}

export interface AutoOverviewCallbacks {
  onStateChange: (patch: Partial<AutoOverviewState>) => void;
  onReload: () => void;
  onNotify?: (msg: string, isError?: boolean) => void;
  onOpenSettings?: () => void;
}

export interface AutoOverviewSlots {
  headerSlot?: TemplateResult | typeof nothing;
  beforeDevicesSlot?: TemplateResult | typeof nothing;
  afterDevicesSlot?: TemplateResult | typeof nothing;
}
