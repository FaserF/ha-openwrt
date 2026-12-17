import { css, html, nothing, type TemplateResult } from "lit";
import { renderEmptyState, renderHeroCard, renderSkeletonRows, renderStatusPill } from "./primitives";
import { FASERF_THEMES, getStoredFaserfTheme, setStoredFaserfTheme } from "./tokens.css";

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
  description?: { suggested_value?: unknown };
  options?: Array<string | [string, string]> | Record<string, string>;
  selector?: Record<string, any>;
}

export interface HaOptionsFlowStep {
  flow_id: string;
  type: "form" | "create_entry" | "abort" | string;
  step_id?: string;
  data_schema?: HaSchemaField[];
  errors?: Record<string, string>;
  reason?: string;
}

export interface ConfigViewState {
  entries?: HaConfigEntrySummary[];
  selectedEntryId?: string;
  flow?: HaOptionsFlowStep | null;
  values: Record<string, unknown>;
  loading?: boolean;
  saving?: boolean;
  error?: string;
  savedMsg?: string;
}

export interface ConfigHassApi {
  callApi: <T = unknown>(method: string, path: string, data?: Record<string, unknown>) => Promise<T>;
}

export const haConfigStyles = css`
  .ha-cfg-field {
    display: flex;
    flex-direction: column;
    gap: 5px;
    margin-bottom: 12px;
  }
  .ha-cfg-label {
    font-size: 0.78rem;
    font-weight: 600;
    color: var(--primary-text-color);
  }
  .ha-cfg-input,
  .ha-cfg-select {
    width: 100%;
    padding: 9px 12px;
    border-radius: 10px;
    border: 1px solid var(--ha-ui-glass-border);
    background: var(--surface-2);
    color: var(--primary-text-color);
    font: inherit;
    font-size: 0.86rem;
  }
  .ha-cfg-toggle-row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    padding: 10px 12px;
    border-radius: 10px;
    background: var(--surface-2);
    border: 1px solid var(--ha-ui-glass-border);
    margin-bottom: 10px;
  }
`;

export async function loadIntegrationOptionsFlow(
  hass: ConfigHassApi,
  domain: string,
  preferredEntryId?: string,
): Promise<Partial<ConfigViewState>> {
  const entries = await hass.callApi<HaConfigEntrySummary[]>(
    "GET",
    `config/config_entries/entry?domain=${encodeURIComponent(domain)}`,
  );
  if (!entries.length) {
    return { entries: [], flow: null, values: {}, loading: false };
  }
  const target = entries.find((e) => e.entry_id === preferredEntryId) ?? entries[0];
  if (target.supports_options === false) {
    return { entries, selectedEntryId: target.entry_id, flow: null, values: {}, loading: false };
  }
  const flow = await hass.callApi<HaOptionsFlowStep>("POST", "config/config_entries/options/flow", {
    handler: target.entry_id,
  });
  const values: Record<string, unknown> = {};
  for (const field of flow.data_schema ?? []) {
    const suggested = field.description?.suggested_value;
    values[field.name] = suggested !== undefined ? suggested : field.default ?? "";
  }
  return { entries, selectedEntryId: target.entry_id, flow, values, loading: false, error: "" };
}

export async function submitIntegrationOptionsFlow(
  hass: ConfigHassApi,
  flowId: string,
  values: Record<string, unknown>,
): Promise<HaOptionsFlowStep> {
  return hass.callApi<HaOptionsFlowStep>("POST", `config/config_entries/options/flow/${flowId}`, values);
}

function prettifyFieldName(name: string): string {
  return name.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function renderConfigView(
  domain: string,
  state: ConfigViewState,
  onValueChange: (key: string, val: unknown) => void,
  onSubmit: () => void,
  onReload: (entryId?: string) => void,
  host?: HTMLElement,
): TemplateResult {
  const currentTheme = getStoredFaserfTheme();
  const appearanceCard = host
    ? html`
        <div class="ha-glass-card">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">
            <div>
              <div class="ha-hero-eyebrow">Appearance (This Device)</div>
              <div style="font-size:0.82rem;color:var(--muted);margin-top:2px">Choose your preferred theme preset.</div>
            </div>
            <div style="display:flex;gap:6px;flex-wrap:wrap">
              ${FASERF_THEMES.map(
                (t) => html`
                  <button
                    class="ha-ui-btn ${currentTheme === t.id ? "primary" : ""}"
                    style="padding:6px 12px;font-size:0.78rem"
                    @click=${() => {
                      setStoredFaserfTheme(t.id, host);
                      (host as HTMLElement & { requestUpdate?: () => void }).requestUpdate?.();
                    }}
                  >
                    ${t.label}
                  </button>
                `,
              )}
            </div>
          </div>
        </div>
      `
    : nothing;

  if (state.loading) return html`${appearanceCard}${renderSkeletonRows(4, 54)}`;
  const entries = state.entries ?? [];
  if (!entries.length) {
    return html`${appearanceCard}${renderEmptyState({
      title: "No Config Entries Found",
      subtitle: `Configure ${domain} in Home Assistant Settings -> Devices & Services.`,
      actionLabel: "Open HA Integrations",
      onAction: () => window.parent?.location?.assign("/config/integrations"),
    })}`;
  }

  const active = entries.find((e) => e.entry_id === state.selectedEntryId) ?? entries[0];
  const schema = state.flow?.data_schema ?? [];

  return html`
    <div class="ha-tab-enter">
      ${appearanceCard}
      ${renderHeroCard({
        eyebrow: "Integration Config",
        value: active.title || domain,
        subtitle: `Entry state: ${active.state}`,
        badge: renderStatusPill(active.state === "loaded" ? "Loaded" : active.state, active.state === "loaded" ? "pos" : "warn"),
        actions: html`
          <a class="ha-ui-btn" href=${`/config/integrations/integration/${domain}`} target="_top">
            HA Settings ↗
          </a>
        `,
      })}

      ${entries.length > 1
        ? html`
            <div class="ha-glass-card">
              <label class="ha-cfg-label" for="ha-cfg-entry">Config Entry</label>
              <select
                id="ha-cfg-entry"
                class="ha-cfg-select"
                .value=${active.entry_id}
                @change=${(e: Event) => onReload((e.target as HTMLSelectElement).value)}
              >
                ${entries.map((entry) => html`<option value=${entry.entry_id}>${entry.title}</option>`)}
              </select>
            </div>
          `
        : nothing}

      <div class="ha-glass-card">
        ${!schema.length
          ? renderEmptyState({
              title: "No Inline Options Available",
              subtitle: "This integration uses multi-step or entity-based configuration in Home Assistant Settings.",
              actionLabel: "Open in HA Settings",
              onAction: () => window.parent?.location?.assign(`/config/integrations/integration/${domain}`),
            })
          : html`
              ${schema.map((field) => renderSchemaField(field, state.values[field.name], onValueChange))}
              ${state.error ? html`<div style="color:var(--neg);font-size:0.84rem;margin-bottom:10px">${state.error}</div>` : nothing}
              ${state.savedMsg ? html`<div style="color:var(--pos);font-size:0.84rem;margin-bottom:10px">${state.savedMsg}</div>` : nothing}
              <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:8px">
                <button class="ha-ui-btn" ?disabled=${state.saving} @click=${() => onReload(active.entry_id)}>Reset</button>
                <button class="ha-ui-btn primary" ?disabled=${state.saving} @click=${onSubmit}>
                  ${state.saving ? "Saving..." : "Save Options"}
                </button>
              </div>
            `}
      </div>
    </div>
  `;
}

function renderSchemaField(
  field: HaSchemaField,
  value: unknown,
  onValueChange: (key: string, val: unknown) => void,
): TemplateResult {
  const label = prettifyFieldName(field.name);
  const isBool = field.type === "boolean" || Boolean(field.selector?.boolean !== undefined);
  if (isBool) {
    return html`
      <label class="ha-cfg-toggle-row">
        <span class="ha-cfg-label">${label}</span>
        <input
          type="checkbox"
          .checked=${Boolean(value)}
          @change=${(e: Event) => onValueChange(field.name, (e.target as HTMLInputElement).checked)}
        />
      </label>
    `;
  }

  const selectOpts = field.options ?? field.selector?.select?.options;
  if (selectOpts) {
    const normalized: Array<[string, string]> = Array.isArray(selectOpts)
      ? selectOpts.map((o) => (Array.isArray(o) ? [String(o[0]), String(o[1])] : [String(o), String(o)]))
      : Object.entries(selectOpts).map(([k, v]) => [k, String(v)]);
    return html`
      <div class="ha-cfg-field">
        <label class="ha-cfg-label">${label}</label>
        <select
          class="ha-cfg-select"
          .value=${String(value ?? "")}
          @change=${(e: Event) => onValueChange(field.name, (e.target as HTMLSelectElement).value)}
        >
          ${normalized.map(([val, lbl]) => html`<option value=${val}>${lbl}</option>`)}
        </select>
      </div>
    `;
  }

  const isNum = field.type === "integer" || field.type === "float" || Boolean(field.selector?.number);
  const isSecret = field.name.includes("token") || field.name.includes("password") || field.name.includes("key");
  return html`
    <div class="ha-cfg-field">
      <label class="ha-cfg-label">${label}</label>
      <input
        class="ha-cfg-input"
        type=${isNum ? "number" : isSecret ? "password" : "text"}
        .value=${String(value ?? "")}
        @input=${(e: Event) => {
          const raw = (e.target as HTMLInputElement).value;
          onValueChange(field.name, isNum ? (raw === "" ? 0 : Number(raw)) : raw);
        }}
      />
    </div>
  `;
}
