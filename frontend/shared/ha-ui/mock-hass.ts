import type { ConfigHassApi, HaConfigEntrySummary, HaOptionsFlowStep } from "./config-view/types";
import type {
  HaDeviceRegistryEntry,
  HaEntityRegistryEntry,
  HaStateObj,
  OverviewHassApi,
} from "./overview-view";

export interface DemoActivityEntry {
  id: number;
  timestamp: string;
  kind: "ws" | "api" | "service" | "scenario" | "reset";
  target: string;
  summary: string;
}

export interface DemoScenarioPatch {
  label?: string;
  description?: string;
  states?: Record<string, Partial<HaStateObj> & { state: string }>;
  ws_responses?: Record<string, unknown>;
}

export interface DemoFixture {
  schema_version?: number;
  domain: string;
  integration_name?: string;
  description?: string;
  panel?: {
    element?: string;
    entry?: string;
    title?: string;
  };
  config_entries?: HaConfigEntrySummary[];
  devices?: HaDeviceRegistryEntry[];
  entities?: HaEntityRegistryEntry[];
  states?: Record<string, HaStateObj>;
  options_flow?: HaOptionsFlowStep | null;
  translations?: Record<string, string>;
  ws_responses?: Record<string, unknown>;
  http_routes?: Record<string, unknown>;
  plugin_config?: Record<string, unknown>;
  scenarios?: Record<string, DemoScenarioPatch>;
}

export interface MockHassInstance extends ConfigHassApi, OverviewHassApi {
  states: Record<string, HaStateObj>;
  user: { id: string; name: string; is_admin: boolean };
  locale: { language: string };
  language: string;
  callWS: <T = unknown>(msg: Record<string, unknown>) => Promise<T>;
  callApi: <T = unknown>(method: string, path: string, data?: Record<string, unknown>) => Promise<T>;
  callService: (domain: string, service: string, data?: Record<string, unknown>) => Promise<unknown>;
}

export interface MockHassController {
  hass: MockHassInstance;
  reset: () => void;
  applyScenario: (scenarioId: string) => boolean;
  getActivityLog: () => DemoActivityEntry[];
  subscribe: (listener: (hass: MockHassInstance, log: DemoActivityEntry[]) => void) => () => void;
}

export interface CreateMockHassOptions {
  language?: string;
  userName?: string;
  onMutate?: (hass: MockHassInstance, entry: DemoActivityEntry) => void;
}

function deepClone<T>(value: T): T {
  if (typeof structuredClone === "function") {
    return structuredClone(value);
  }
  return JSON.parse(JSON.stringify(value)) as T;
}

function normalizeEntityIds(data?: Record<string, unknown>): string[] {
  const raw = data?.entity_id;
  if (typeof raw === "string") return [raw];
  if (Array.isArray(raw)) return raw.filter((v): v is string => typeof v === "string");
  return [];
}

/**
 * Create an interactive in-memory Home Assistant `hass` mock backed by a canonical
 * `tests/fixtures/demo-data.json` fixture. Works identically in Vitest, Playwright,
 * and the Astro Starlight GitHub Pages `/preview/` workbench.
 */
export function createMockHass(
  sourceFixture: DemoFixture,
  options: CreateMockHassOptions = {},
): MockHassController {
  const baseFixture = deepClone(sourceFixture);
  let stateMap: Record<string, HaStateObj> = {};
  let devices: HaDeviceRegistryEntry[] = [];
  let entities: HaEntityRegistryEntry[] = [];
  let configEntries: HaConfigEntrySummary[] = [];
  let optionsFlow: HaOptionsFlowStep | null = null;
  let wsResponses: Record<string, unknown> = {};
  let translations: Record<string, string> = {};
  let activityLog: DemoActivityEntry[] = [];
  let seq = 0;

  const listeners = new Set<(hass: MockHassInstance, log: DemoActivityEntry[]) => void>();

  const loadFromBase = (): void => {
    const snap = deepClone(baseFixture);
    stateMap = snap.states ?? {};
    devices = snap.devices ?? [];
    entities = snap.entities ?? [];
    configEntries =
      snap.config_entries && snap.config_entries.length > 0
        ? snap.config_entries
        : [
            {
              entry_id: `${snap.domain}_demo_entry`,
              domain: snap.domain,
              title: snap.integration_name || snap.domain,
              state: "loaded",
              supports_options: Boolean(snap.options_flow),
            },
          ];
    optionsFlow = snap.options_flow ?? null;
    wsResponses = snap.ws_responses ?? {};
    translations = snap.translations ?? {};
  };

  loadFromBase();

  const record = (kind: DemoActivityEntry["kind"], target: string, summary: string): void => {
    const entry: DemoActivityEntry = {
      id: ++seq,
      timestamp: new Date().toISOString(),
      kind,
      target,
      summary,
    };
    activityLog = [entry, ...activityLog].slice(0, 80);
    if (options.onMutate) {
      options.onMutate(hass, entry);
    }
    for (const fn of listeners) {
      fn(hass, activityLog);
    }
  };

  const notifyStates = (): void => {
    hass.states = { ...stateMap };
  };

  const applyOptionsValues = (submitted: Record<string, unknown>): void => {
    if (!optionsFlow?.data_schema) return;
    for (const field of optionsFlow.data_schema) {
      if (submitted[field.name] !== undefined) {
        field.description = {
          ...(field.description ?? {}),
          suggested_value: submitted[field.name],
        };
      }
    }
  };

  const hass: MockHassInstance = {
    states: stateMap,
    user: { id: "demo_user", name: options.userName || "Demo User", is_admin: true },
    locale: { language: options.language || "en" },
    language: options.language || "en",

    async callWS<T = unknown>(msg: Record<string, unknown>): Promise<T> {
      const msgType = String(msg.type || "");
      if (msgType === "config/entity_registry/list") {
        record("ws", msgType, `Returned ${entities.length} entities`);
        return deepClone(entities) as T;
      }
      if (msgType === "config/device_registry/list") {
        record("ws", msgType, `Returned ${devices.length} devices`);
        return deepClone(devices) as T;
      }
      if (msgType === "frontend/get_translations") {
        record("ws", msgType, `Loaded ${Object.keys(translations).length} translation keys`);
        return { resources: deepClone(translations) } as T;
      }
      if (Object.prototype.hasOwnProperty.call(wsResponses, msgType)) {
        record("ws", msgType, "Served mock WS payload");
        return deepClone(wsResponses[msgType]) as T;
      }
      record("ws", msgType, "Default empty mock WS response");
      return {} as T;
    },

    async callApi<T = unknown>(
      method: string,
      apiPath: string,
      data?: Record<string, unknown>,
    ): Promise<T> {
      const verb = method.toUpperCase();
      const cleanPath = apiPath.replace(/^\/+/, "");
      if (verb === "GET" && cleanPath.startsWith("config/config_entries/entry")) {
        record("api", `${verb} ${cleanPath}`, `Returned ${configEntries.length} config entries`);
        return deepClone(configEntries) as T;
      }
      if (verb === "POST" && cleanPath === "config/config_entries/options/flow") {
        record("api", `${verb} ${cleanPath}`, "Opened options flow");
        if (optionsFlow) {
          return deepClone(optionsFlow) as T;
        }
        return {
          flow_id: `${baseFixture.domain}_demo_flow`,
          type: "form",
          step_id: "init",
          data_schema: [],
        } as T;
      }
      if (verb === "POST" && cleanPath.startsWith("config/config_entries/options/flow/")) {
        applyOptionsValues(data ?? {});
        record("api", `${verb} ${cleanPath}`, `Saved options (${Object.keys(data ?? {}).length} fields)`);
        return {
          flow_id: optionsFlow?.flow_id ?? `${baseFixture.domain}_demo_flow`,
          type: "create_entry",
          title: baseFixture.integration_name || baseFixture.domain,
          result: deepClone(data ?? {}),
        } as T;
      }
      if (verb === "POST" && /config\/config_entries\/entry\/[^/]+\/reload$/.test(cleanPath)) {
        record("api", `${verb} ${cleanPath}`, "Reloaded demo config entry");
        return { require_restart: false } as T;
      }
      record("api", `${verb} ${cleanPath}`, "Mock API acknowledged");
      return { ok: true } as T;
    },

    async callService(
      domain: string,
      service: string,
      data?: Record<string, unknown>,
    ): Promise<unknown> {
      const ids = normalizeEntityIds(data);
      const nowIso = new Date().toISOString();
      for (const eid of ids) {
        const cur = stateMap[eid];
        if (!cur) continue;
        const next: HaStateObj = { ...cur, attributes: { ...cur.attributes }, last_updated: nowIso };
        if (service === "turn_on") {
          next.state = "on";
          next.last_changed = nowIso;
        } else if (service === "turn_off") {
          next.state = "off";
          next.last_changed = nowIso;
        } else if (service === "toggle") {
          next.state = cur.state === "on" ? "off" : "on";
          next.last_changed = nowIso;
        } else if (service === "press") {
          next.state = nowIso;
          next.last_changed = nowIso;
        } else if (service === "select_option" && data?.option !== undefined) {
          next.state = String(data.option);
          next.last_changed = nowIso;
        } else if (service === "set_value" && data?.value !== undefined) {
          next.state = String(data.value);
          next.last_changed = nowIso;
        }
        stateMap[eid] = next;
      }
      notifyStates();
      record("service", `${domain}.${service}`, ids.length > 0 ? ids.join(", ") : JSON.stringify(data ?? {}));
      return { ok: true, entity_ids: ids };
    },
  };

  const reset = (): void => {
    loadFromBase();
    notifyStates();
    record("reset", baseFixture.domain, "Reset demo data to initial fixture");
  };

  const applyScenario = (scenarioId: string): boolean => {
    const patch = baseFixture.scenarios?.[scenarioId];
    if (!patch) return false;
    loadFromBase();
    const nowIso = new Date().toISOString();
    if (patch.states) {
      for (const [eid, partial] of Object.entries(patch.states)) {
        const existing = stateMap[eid] ?? { entity_id: eid, state: "unknown", attributes: {} };
        stateMap[eid] = {
          ...existing,
          ...partial,
          entity_id: eid,
          attributes: { ...(existing.attributes ?? {}), ...(partial.attributes ?? {}) },
          last_changed: nowIso,
          last_updated: nowIso,
        };
      }
    }
    if (patch.ws_responses) {
      wsResponses = { ...wsResponses, ...deepClone(patch.ws_responses) };
    }
    notifyStates();
    record("scenario", scenarioId, patch.label || `Applied scenario ${scenarioId}`);
    return true;
  };

  return {
    hass,
    reset,
    applyScenario,
    getActivityLog: () => [...activityLog],
    subscribe: (listener) => {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
  };
}
