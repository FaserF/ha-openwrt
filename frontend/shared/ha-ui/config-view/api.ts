import type {
  ConfigHassApi,
  ConfigViewState,
  HaConfigEntrySummary,
  HaOptionsFlowStep,
  HaSchemaField,
} from "./types";

export function extractFlowValues(flow: HaOptionsFlowStep | null | undefined): Record<string, unknown> {
  const values: Record<string, unknown> = {};
  for (const field of flow?.data_schema ?? []) {
    const suggested = field.description?.suggested_value;
    if (suggested !== undefined) {
      values[field.name] = suggested;
    } else if (field.default !== undefined) {
      values[field.name] = field.default;
    } else if (field.type === "boolean" || field.selector?.boolean !== undefined) {
      values[field.name] = false;
    } else if (field.selector?.select?.multiple) {
      values[field.name] = [];
    } else {
      values[field.name] = "";
    }
  }
  return values;
}

export async function loadIntegrationOptionsFlow(
  hass: ConfigHassApi,
  domain: string,
  preferredEntryId?: string,
  cached?: {
    entries?: HaConfigEntrySummary[];
    liveTranslations?: Record<string, string>;
  },
): Promise<Partial<ConfigViewState>> {
  const entries =
    cached?.entries && cached.entries.length > 0
      ? cached.entries
      : await hass.callApi<HaConfigEntrySummary[]>(
          "GET",
          `config/config_entries/entry?domain=${encodeURIComponent(domain)}`,
        );
  if (!entries.length) {
    return { entries: [], flow: null, values: {}, stepHistory: [], loading: false };
  }
  const target = entries.find((e) => e.entry_id === preferredEntryId) ?? entries[0];
  if (target.supports_options === false) {
    return {
      entries,
      selectedEntryId: target.entry_id,
      flow: null,
      values: {},
      stepHistory: [],
      liveTranslations: cached?.liveTranslations ?? {},
      loading: false,
    };
  }
  const hasCachedTranslations =
    cached?.liveTranslations !== undefined && Object.keys(cached.liveTranslations).length > 0;
  const translationsPromise: Promise<Record<string, string>> = hasCachedTranslations
    ? Promise.resolve(cached!.liveTranslations!)
    : hass.callWS
      ? hass
          .callWS<{ resources?: Record<string, string> }>({
            type: "frontend/get_translations",
            category: "options",
            integration: domain,
            language: hass.language || "en",
          })
          .then((res) => res?.resources ?? {})
          .catch(() => ({}))
      : Promise.resolve({});
  const [flow, liveTranslations] = await Promise.all([
    hass.callApi<HaOptionsFlowStep>("POST", "config/config_entries/options/flow", {
      handler: target.entry_id,
    }),
    translationsPromise,
  ]);
  return {
    entries,
    selectedEntryId: target.entry_id,
    flow,
    stepHistory: flow.step_id ? [flow.step_id] : [],
    values: extractFlowValues(flow),
    liveTranslations,
    loading: false,
    error: "",
  };
}

export async function submitIntegrationOptionsFlow(
  hass: ConfigHassApi,
  flowId: string,
  values: Record<string, unknown>,
  schema?: HaSchemaField[],
): Promise<HaOptionsFlowStep> {
  const payload = schema ? cleanFlowSubmitValues(schema, values) : values;
  return hass.callApi<HaOptionsFlowStep>("POST", `config/config_entries/options/flow/${flowId}`, payload);
}

export function cleanFlowSubmitValues(
  schema: HaSchemaField[],
  values: Record<string, unknown>,
): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  const byName = new Map(schema.map((f) => [f.name, f]));
  for (const [k, v] of Object.entries(values)) {
    const field = byName.get(k);
    if (field?.optional && (v === "" || v === undefined || v === null)) {
      continue;
    }
    out[k] = v;
  }
  return out;
}

export async function reloadIntegrationConfigEntry(hass: ConfigHassApi, entryId: string): Promise<void> {
  await hass.callApi("POST", `config/config_entries/entry/${encodeURIComponent(entryId)}/reload`);
}
