import type {
  ConfigHassApi,
  ConfigViewState,
  HaConfigEntrySummary,
  HaOptionsFlowStep,
  HaSchemaField,
} from "./types";

export function isFlowDirty(
  initialValues: Record<string, unknown> | undefined,
  values: Record<string, unknown>,
): boolean {
  if (!initialValues) return false;
  const keys = new Set([...Object.keys(initialValues), ...Object.keys(values)]);
  for (const key of keys) {
    const a = initialValues[key];
    const b = values[key];
    if (a === b) continue;
    if (JSON.stringify(a ?? null) !== JSON.stringify(b ?? null)) return true;
  }
  return false;
}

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

function getLang(hass?: ConfigHassApi): string {
  return (hass?.locale?.language || hass?.language || "en").toLowerCase();
}

export function resolveFlowLocale(explicit?: "en" | "de", hass?: ConfigHassApi): "en" | "de" {
  if (explicit === "de" || explicit === "en") return explicit;
  return getLang(hass).startsWith("de") ? "de" : "en";
}

function lookupTranslation(
  domain: string,
  suffix: string,
  translations?: Record<string, string>,
): string | undefined {
  if (!translations) return undefined;
  return (
    translations[`component.${domain}.options.${suffix}`] ||
    translations[`component.${domain}.config.${suffix}`]
  );
}

export function resolveFlowStepMeta(
  domain: string,
  stepId: string | undefined,
  translations?: Record<string, string>,
  fallback?: { title?: string; description?: string },
): { title?: string; description?: string } {
  if (!stepId) return fallback ?? {};
  return {
    title: lookupTranslation(domain, `step.${stepId}.title`, translations) || fallback?.title,
    description:
      lookupTranslation(domain, `step.${stepId}.description`, translations) || fallback?.description,
  };
}

export function resolveMenuOptionMeta(
  domain: string,
  stepId: string | undefined,
  optionId: string,
  fallbackLabel: string,
  translations?: Record<string, string>,
): { label: string; description?: string } {
  const label =
    (stepId && lookupTranslation(domain, `step.${stepId}.menu_options.${optionId}`, translations)) ||
    fallbackLabel;
  const description = stepId
    ? lookupTranslation(domain, `step.${stepId}.menu_option_descriptions.${optionId}`, translations)
    : undefined;
  return { label, description };
}

export function resolveFlowError(
  domain: string,
  errorKey: string,
  translations?: Record<string, string>,
  locale: "en" | "de" = "en",
): string {
  const translated = lookupTranslation(domain, `error.${errorKey}`, translations);
  if (translated) return translated;
  const defaults: Record<string, [string, string]> = {
    cannot_connect: ["Failed to connect.", "Verbindung fehlgeschlagen."],
    invalid_auth: ["Invalid authentication credentials.", "Ungültige Zugangsdaten."],
    unknown: ["Unexpected error occurred.", "Ein unerwarteter Fehler ist aufgetreten."],
  };
  const pair = defaults[errorKey];
  if (pair) return locale === "de" ? pair[1] : pair[0];
  return errorKey.replace(/_/g, " ");
}

export function resolveFlowAbortReason(
  domain: string,
  reason: string | undefined,
  translations?: Record<string, string>,
  locale: "en" | "de" = "en",
): string {
  if (!reason) return locale === "de" ? "Der Konfigurationsdialog wurde beendet." : "The configuration flow ended.";
  const translated = lookupTranslation(domain, `abort.${reason}`, translations);
  if (translated) return translated;
  if (reason === "already_configured") {
    return locale === "de" ? "Dieser Dienst ist bereits eingerichtet." : "This service is already configured.";
  }
  return reason.replace(/_/g, " ");
}

async function fetchFlowTranslations(
  hass: ConfigHassApi,
  domain: string,
): Promise<Record<string, string>> {
  if (!hass.callWS) return {};
  const language = getLang(hass) || "en";
  const fetchCat = (category: "options" | "config") =>
    hass
      .callWS!<{ resources?: Record<string, string> }>({
        type: "frontend/get_translations",
        category,
        integration: domain,
        language,
      })
      .then((res) => res?.resources ?? {})
      .catch(() => ({} as Record<string, string>));
  const [optRes, cfgRes] = await Promise.all([fetchCat("options"), fetchCat("config")]);
  return { ...cfgRes, ...optRes };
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
    return { entries: [], flow: null, values: {}, initialValues: {}, dirty: false, stepHistory: [], loading: false };
  }
  const target = entries.find((e) => e.entry_id === preferredEntryId) ?? entries[0];
  if (target.supports_options === false) {
    return {
      entries,
      selectedEntryId: target.entry_id,
      flow: null,
      values: {},
      initialValues: {},
      dirty: false,
      stepHistory: [],
      liveTranslations: cached?.liveTranslations ?? {},
      loading: false,
    };
  }
  const hasCachedTranslations =
    cached?.liveTranslations !== undefined && Object.keys(cached.liveTranslations).length > 0;
  const translationsPromise = hasCachedTranslations
    ? Promise.resolve(cached!.liveTranslations!)
    : fetchFlowTranslations(hass, domain);
  const [flow, liveTranslations] = await Promise.all([
    hass.callApi<HaOptionsFlowStep>("POST", "config/config_entries/options/flow", {
      handler: target.entry_id,
    }),
    translationsPromise,
  ]);
  const initialValues = extractFlowValues(flow);
  return {
    entries,
    selectedEntryId: target.entry_id,
    flow,
    stepHistory: flow.step_id ? [flow.step_id] : [],
    values: { ...initialValues },
    initialValues,
    dirty: false,
    liveTranslations,
    loading: false,
    error: "",
  };
}

export async function pollIntegrationOptionsProgress(
  hass: ConfigHassApi,
  flowId: string,
): Promise<HaOptionsFlowStep> {
  return hass.callApi<HaOptionsFlowStep>("GET", `config/config_entries/options/flow/${flowId}`);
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
