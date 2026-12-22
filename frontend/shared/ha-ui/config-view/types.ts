import type { HaRepoMeta } from "../../vite-repo-meta";

export interface HaConfigEntrySummary {
  entry_id: string;
  domain: string;
  title: string;
  state: string;
  supports_options?: boolean;
}

export interface HaSchemaField {
  name: string;
  type: string;
  default?: unknown;
  required?: boolean;
  optional?: boolean;
  description?: { suggested_value?: unknown; [k: string]: unknown };
  options?: Array<string | [string, string]> | Record<string, string>;
  selector?: Record<string, any>;
  valueMin?: number;
  valueMax?: number;
}

export interface HaOptionsFlowStep {
  flow_id: string;
  type: "form" | "menu" | "show_progress" | "create_entry" | "abort" | string;
  step_id?: string;
  data_schema?: HaSchemaField[];
  menu_options?: string[] | Record<string, string>;
  errors?: Record<string, string>;
  description_placeholders?: Record<string, string>;
  reason?: string;
  progress_action?: string;
}

export interface ConfigViewState {
  entries?: HaConfigEntrySummary[];
  selectedEntryId?: string;
  flow?: HaOptionsFlowStep | null;
  stepHistory?: string[];
  values: Record<string, unknown>;
  initialValues?: Record<string, unknown>;
  dirty?: boolean;
  liveTranslations?: Record<string, string>;
  openInfoKeys?: Record<string, boolean>;
  revealedSecrets?: Record<string, boolean>;
  loading?: boolean;
  saving?: boolean;
  reloadingEntry?: boolean;
  pollingProgress?: boolean;
  error?: string;
  savedMsg?: string;
}

export interface ConfigHassApi {
  language?: string;
  locale?: { language?: string };
  states?: Record<string, { entity_id: string; state: string; attributes?: Record<string, any> }>;
  callWS?: <T = unknown>(msg: Record<string, unknown>) => Promise<T>;
  callApi: <T = unknown>(method: string, path: string, data?: Record<string, unknown>) => Promise<T>;
}

export interface ConfigViewRenderOptions {
  meta?: HaRepoMeta;
  hass?: ConfigHassApi;
  locale?: "en" | "de";
  standalone?: boolean;
  onToggleInfo?: (key: string) => void;
  onToggleSecret?: (key: string) => void;
  onSelectMenu?: (nextStepId: string) => void;
  onBackStep?: () => void;
  onOpenReadme?: (sectionId: string) => void;
  onReloadEntry?: (entryId: string) => void;
  onNavigateHa?: (path: string) => void;
  onCopyDeepLink?: (url: string) => void;
}
