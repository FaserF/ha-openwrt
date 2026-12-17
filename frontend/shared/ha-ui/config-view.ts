import { css, html, nothing, type TemplateResult } from "lit";
import type { HaRepoMeta } from "../vite-repo-meta";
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
  liveTranslations?: Record<string, string>;
  openInfoKeys?: Record<string, boolean>;
  revealedSecrets?: Record<string, boolean>;
  loading?: boolean;
  saving?: boolean;
  reloadingEntry?: boolean;
  error?: string;
  savedMsg?: string;
}

export interface ConfigHassApi {
  language?: string;
  states?: Record<string, { entity_id: string; state: string; attributes?: Record<string, any> }>;
  callWS?: <T = unknown>(msg: Record<string, unknown>) => Promise<T>;
  callApi: <T = unknown>(method: string, path: string, data?: Record<string, unknown>) => Promise<T>;
}

export interface ConfigViewRenderOptions {
  meta?: HaRepoMeta;
  hass?: ConfigHassApi;
  onToggleInfo?: (key: string) => void;
  onToggleSecret?: (key: string) => void;
  onSelectMenu?: (nextStepId: string) => void;
  onOpenReadme?: (sectionId: string) => void;
  onReloadEntry?: (entryId: string) => void;
}

export const haConfigStyles = css`
  .ha-cfg-field {
    display: flex;
    flex-direction: column;
    gap: 6px;
    margin-bottom: 14px;
  }
  .ha-cfg-label-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }
  .ha-cfg-label {
    font-size: 0.81rem;
    font-weight: 600;
    color: var(--primary-text-color);
  }
  .ha-cfg-info-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 22px;
    height: 22px;
    border-radius: 50%;
    border: 1px solid var(--ha-ui-glass-border);
    background: var(--ha-ui-glass-bg);
    color: var(--muted);
    font-size: 0.72rem;
    font-weight: 700;
    cursor: pointer;
    flex-shrink: 0;
    transition: border-color 150ms ease, color 150ms ease, background 150ms ease;
  }
  .ha-cfg-info-btn:hover,
  .ha-cfg-info-btn.active {
    border-color: var(--accent);
    color: var(--accent);
    background: color-mix(in srgb, var(--accent) 14%, transparent);
  }
  .ha-cfg-info-box {
    padding: 10px 12px;
    border-radius: 10px;
    background: color-mix(in srgb, var(--accent) 8%, var(--surface-2));
    border: 1px solid color-mix(in srgb, var(--accent) 28%, var(--ha-ui-glass-border));
    font-size: 0.78rem;
    line-height: 1.45;
    color: var(--primary-text-color);
  }
  .ha-cfg-info-links {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-top: 8px;
  }
  .ha-cfg-input,
  .ha-cfg-select,
  .ha-cfg-textarea {
    width: 100%;
    padding: 9px 12px;
    border-radius: 10px;
    border: 1px solid var(--ha-ui-glass-border);
    background: var(--surface-2);
    color: var(--primary-text-color);
    font: inherit;
    font-size: 0.86rem;
    outline: none;
    transition: border-color 150ms ease, box-shadow 150ms ease;
  }
  .ha-cfg-input:focus,
  .ha-cfg-select:focus,
  .ha-cfg-textarea:focus {
    border-color: var(--accent);
    box-shadow: var(--ha-ui-focus-ring);
  }
  .ha-cfg-toggle-card {
    display: flex;
    flex-direction: column;
    gap: 8px;
    padding: 11px 13px;
    border-radius: 12px;
    background: var(--surface-2);
    border: 1px solid var(--ha-ui-glass-border);
    margin-bottom: 12px;
  }
  .ha-cfg-toggle-top {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
  }
  .ha-switch {
    position: relative;
    display: inline-flex;
    align-items: center;
    width: 44px;
    height: 24px;
    flex-shrink: 0;
    cursor: pointer;
  }
  .ha-switch input {
    opacity: 0;
    width: 0;
    height: 0;
  }
  .ha-switch-track {
    position: absolute;
    inset: 0;
    border-radius: 999px;
    background: color-mix(in srgb, var(--muted) 35%, transparent);
    border: 1px solid var(--ha-ui-glass-border);
    transition: background 180ms ease, border-color 180ms ease;
  }
  .ha-switch-track::after {
    content: "";
    position: absolute;
    top: 2px;
    left: 2px;
    width: 18px;
    height: 18px;
    border-radius: 50%;
    background: #fff;
    box-shadow: 0 2px 5px rgba(0, 0, 0, 0.25);
    transition: transform 180ms var(--ha-ui-spring);
  }
  .ha-switch input:checked + .ha-switch-track {
    background: var(--accent);
    border-color: transparent;
  }
  .ha-switch input:checked + .ha-switch-track::after {
    transform: translateX(20px);
  }
  .ha-cfg-pills {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }
  .ha-cfg-pill-opt {
    border: 1px solid var(--ha-ui-glass-border);
    background: var(--surface-2);
    color: var(--muted);
    border-radius: 10px;
    padding: 7px 12px;
    font: inherit;
    font-size: 0.8rem;
    font-weight: 600;
    cursor: pointer;
    transition: all 150ms ease;
  }
  .ha-cfg-pill-opt.active {
    background: color-mix(in srgb, var(--accent) 18%, transparent);
    color: var(--accent);
    border-color: color-mix(in srgb, var(--accent) 50%, transparent);
  }
  .ha-cfg-range-row {
    display: flex;
    align-items: center;
    gap: 10px;
  }
  .ha-cfg-range-row input[type="range"] {
    flex: 1 1 auto;
    accent-color: var(--accent);
  }
  .ha-cfg-menu-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
    gap: 10px;
  }
  .ha-cfg-menu-card {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 4px;
    padding: 14px;
    border-radius: 12px;
    border: 1px solid var(--ha-ui-glass-border);
    background: var(--surface-2);
    color: var(--primary-text-color);
    font: inherit;
    text-align: left;
    cursor: pointer;
    transition: border-color 160ms ease, transform var(--ha-ui-spring-fast);
  }
  .ha-cfg-menu-card:hover {
    border-color: var(--accent);
    transform: translate3d(0, -1px, 0);
  }
  .ha-cfg-err {
    font-size: 0.77rem;
    color: var(--neg);
    margin-top: 2px;
  }
  .ha-cfg-step-head {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
    margin-bottom: 12px;
    padding-bottom: 10px;
    border-bottom: 1px solid var(--ha-ui-glass-border);
  }
`;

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
): Promise<Partial<ConfigViewState>> {
  const entries = await hass.callApi<HaConfigEntrySummary[]>(
    "GET",
    `config/config_entries/entry?domain=${encodeURIComponent(domain)}`,
  );
  if (!entries.length) {
    return { entries: [], flow: null, values: {}, stepHistory: [], loading: false };
  }
  const target = entries.find((e) => e.entry_id === preferredEntryId) ?? entries[0];
  if (target.supports_options === false) {
    return { entries, selectedEntryId: target.entry_id, flow: null, values: {}, stepHistory: [], loading: false };
  }
  const flow = await hass.callApi<HaOptionsFlowStep>("POST", "config/config_entries/options/flow", {
    handler: target.entry_id,
  });
  let liveTranslations: Record<string, string> = {};
  if (hass.callWS) {
    try {
      const res = await hass.callWS<{ resources?: Record<string, string> }>({
        type: "frontend/get_translations",
        category: "options",
        integration: domain,
        language: hass.language || "en",
      });
      liveTranslations = res?.resources ?? {};
    } catch {
      liveTranslations = {};
    }
  }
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
): Promise<HaOptionsFlowStep> {
  return hass.callApi<HaOptionsFlowStep>("POST", `config/config_entries/options/flow/${flowId}`, values);
}

export async function reloadIntegrationConfigEntry(hass: ConfigHassApi, entryId: string): Promise<void> {
  await hass.callApi("POST", `config/config_entries/entry/${encodeURIComponent(entryId)}/reload`);
}

function prettifyFieldName(name: string): string {
  return name.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

function resolveFieldMeta(
  fieldName: string,
  stepId: string | undefined,
  meta?: HaRepoMeta,
  domain?: string,
  liveTranslations?: Record<string, string>,
): { label: string; description?: string } {
  const stepDoc = stepId ? meta?.fieldDocs?.steps?.[stepId] : undefined;
  const liveLabel =
    domain && stepId
      ? liveTranslations?.[`component.${domain}.options.step.${stepId}.data.${fieldName}`]
      : undefined;
  const liveDesc =
    domain && stepId
      ? liveTranslations?.[`component.${domain}.options.step.${stepId}.data_description.${fieldName}`]
      : undefined;
  const label =
    liveLabel ||
    stepDoc?.data?.[fieldName] ||
    meta?.fieldDocs?.flatLabels?.[fieldName] ||
    prettifyFieldName(fieldName);
  const description =
    liveDesc ||
    stepDoc?.dataDescriptions?.[fieldName] ||
    meta?.fieldDocs?.flatDescriptions?.[fieldName] ||
    undefined;
  return { label, description };
}

function renderFieldInfoBlock(
  field: HaSchemaField,
  description: string | undefined,
  isOpen: boolean,
  opts?: ConfigViewRenderOptions,
): TemplateResult | typeof nothing {
  if (!isOpen) return nothing;
  const meta = opts?.meta;
  const constraints: string[] = [`Type: ${field.type || "custom"}`];
  if (field.default !== undefined && field.default !== "") constraints.push(`Default: ${String(field.default)}`);
  const minVal = field.selector?.number?.min ?? field.valueMin;
  const maxVal = field.selector?.number?.max ?? field.valueMax;
  if (minVal !== undefined || maxVal !== undefined) {
    constraints.push(`Range: ${minVal ?? "—"} .. ${maxVal ?? "—"}`);
  }
  return html`
    <div class="ha-cfg-info-box">
      <div>${description || "No detailed inline description configured for this setting."}</div>
      <div style="font-size:0.72rem;color:var(--muted);margin-top:5px">${constraints.join(" • ")}</div>
      <div class="ha-cfg-info-links">
        ${opts?.onOpenReadme && meta?.readmeConfigSectionId
          ? html`
              <button
                type="button"
                class="ha-ui-btn"
                style="padding:4px 10px;font-size:0.74rem"
                @click=${() => opts.onOpenReadme?.(meta.readmeConfigSectionId)}
              >
                Open README & Config
              </button>
            `
          : nothing}
        ${meta?.documentation
          ? html`
              <a
                class="ha-ui-btn"
                style="padding:4px 10px;font-size:0.74rem"
                href=${meta.documentation}
                target="_blank"
                rel="noopener noreferrer"
              >
                GitHub Docs ↗
              </a>
            `
          : nothing}
      </div>
    </div>
  `;
}

function renderInfoTrigger(
  fieldName: string,
  isOpen: boolean,
  onToggle?: (key: string) => void,
): TemplateResult | typeof nothing {
  if (!onToggle) return nothing;
  return html`
    <button
      type="button"
      class="ha-cfg-info-btn ${isOpen ? "active" : ""}"
      title="Show setting details & documentation"
      aria-expanded=${isOpen ? "true" : "false"}
      @click=${(e: Event) => {
        e.preventDefault();
        e.stopPropagation();
        onToggle(fieldName);
      }}
    >
      i
    </button>
  `;
}

export function renderConfigView(
  domain: string,
  state: ConfigViewState,
  onValueChange: (key: string, val: unknown) => void,
  onSubmit: () => void,
  onReload: (entryId?: string) => void,
  host?: HTMLElement,
  opts?: ConfigViewRenderOptions,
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
  const flow = state.flow;
  const schema = flow?.data_schema ?? [];
  const stepDoc = flow?.step_id ? opts?.meta?.fieldDocs?.steps?.[flow.step_id] : undefined;
  const stepTitle = stepDoc?.title || (flow?.step_id ? prettifyFieldName(flow.step_id) : "Options");

  return html`
    <div class="ha-tab-enter">
      ${appearanceCard}
      ${renderHeroCard({
        eyebrow: "Integration Settings",
        value: active.title || domain,
        subtitle: `Entry state: ${active.state}${flow?.step_id ? ` • Step: ${stepTitle}` : ""}`,
        badge: renderStatusPill(active.state === "loaded" ? "Loaded" : active.state, active.state === "loaded" ? "pos" : "warn"),
        actions: html`
          ${opts?.onReloadEntry
            ? html`
                <button
                  class="ha-ui-btn"
                  ?disabled=${state.reloadingEntry}
                  @click=${() => opts.onReloadEntry?.(active.entry_id)}
                >
                  ${state.reloadingEntry ? "Reloading..." : "Reload Entry"}
                </button>
              `
            : nothing}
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
                style="margin-top:6px"
                .value=${active.entry_id}
                @change=${(e: Event) => onReload((e.target as HTMLSelectElement).value)}
              >
                ${entries.map((entry) => html`<option value=${entry.entry_id}>${entry.title}</option>`)}
              </select>
            </div>
          `
        : nothing}

      <div class="ha-glass-card">
        ${flow?.type === "create_entry"
          ? renderEmptyState({
              title: "Settings Saved",
              subtitle: "Your configuration changes have been applied.",
              actionLabel: "Re-open Options",
              onAction: () => onReload(active.entry_id),
            })
          : flow?.type === "abort"
            ? renderEmptyState({
                title: "Options Flow Aborted",
                subtitle: flow.reason ? `Reason: ${flow.reason}` : "The configuration flow ended.",
                actionLabel: "Restart Flow",
                onAction: () => onReload(active.entry_id),
              })
            : flow?.type === "menu" && flow.menu_options
              ? renderMenuStep(flow, stepTitle, stepDoc?.description, opts)
              : !schema.length
                ? renderEmptyState({
                    title: "No Inline Options Available",
                    subtitle: "This integration uses entity-based or zero-config settings.",
                    actionLabel: "Open in HA Settings",
                    onAction: () => window.parent?.location?.assign(`/config/integrations/integration/${domain}`),
                  })
                : html`
                    <div class="ha-cfg-step-head">
                      <div>
                        <strong style="font-size:0.96rem">${stepTitle}</strong>
                        ${stepDoc?.description
                          ? html`<div style="font-size:0.8rem;color:var(--muted);margin-top:2px">${stepDoc.description}</div>`
                          : nothing}
                      </div>
                      ${(state.stepHistory?.length ?? 0) > 1
                        ? renderStatusPill(`Step ${state.stepHistory?.length}`, "accent")
                        : nothing}
                    </div>
                    ${flow?.errors?.base
                      ? html`<div class="ha-cfg-err" style="margin-bottom:10px">${flow.errors.base}</div>`
                      : nothing}
                    ${schema.map((field) =>
                      renderSchemaField(
                        field,
                        state.values[field.name],
                        state,
                        flow?.step_id,
                        flow?.errors?.[field.name],
                        onValueChange,
                        opts,
                      ),
                    )}
                    ${state.error ? html`<div class="ha-cfg-err" style="margin-bottom:10px">${state.error}</div>` : nothing}
                    ${state.savedMsg
                      ? html`<div style="color:var(--pos);font-size:0.84rem;margin-bottom:10px">${state.savedMsg}</div>`
                      : nothing}
                    <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:10px">
                      <button class="ha-ui-btn" ?disabled=${state.saving} @click=${() => onReload(active.entry_id)}>
                        Reset
                      </button>
                      <button class="ha-ui-btn primary" ?disabled=${state.saving} @click=${onSubmit}>
                        ${state.saving ? "Applying..." : "Save & Continue"}
                      </button>
                    </div>
                  `}
      </div>
    </div>
  `;
}

function renderMenuStep(
  flow: HaOptionsFlowStep,
  stepTitle: string,
  stepDescription: string | undefined,
  opts?: ConfigViewRenderOptions,
): TemplateResult {
  const raw = flow.menu_options ?? [];
  const items: Array<[string, string]> = Array.isArray(raw)
    ? raw.map((id) => [id, prettifyFieldName(id)])
    : Object.entries(raw).map(([id, label]) => [id, String(label)]);
  return html`
    <div class="ha-cfg-step-head">
      <div>
        <strong style="font-size:0.96rem">${stepTitle}</strong>
        ${stepDescription ? html`<div style="font-size:0.8rem;color:var(--muted);margin-top:2px">${stepDescription}</div>` : nothing}
      </div>
      ${renderStatusPill("Choose Action", "accent")}
    </div>
    <div class="ha-cfg-menu-grid">
      ${items.map(
        ([id, label]) => html`
          <button
            type="button"
            class="ha-cfg-menu-card"
            @click=${() => opts?.onSelectMenu?.(id)}
          >
            <strong style="font-size:0.9rem">${label}</strong>
            <span style="font-size:0.75rem;color:var(--muted)">Open ${label} step →</span>
          </button>
        `,
      )}
    </div>
  `;
}

function renderSchemaField(
  field: HaSchemaField,
  value: unknown,
  state: ConfigViewState,
  stepId: string | undefined,
  fieldError: string | undefined,
  onValueChange: (key: string, val: unknown) => void,
  opts?: ConfigViewRenderOptions,
): TemplateResult {
  const { label, description } = resolveFieldMeta(
    field.name,
    stepId,
    opts?.meta,
    opts?.meta?.domain,
    state.liveTranslations,
  );
  const infoOpen = Boolean(state.openInfoKeys?.[field.name]);
  const infoBtn = renderInfoTrigger(field.name, infoOpen, opts?.onToggleInfo);
  const infoBox = renderFieldInfoBlock(field, description, infoOpen, opts);
  const errEl = fieldError ? html`<div class="ha-cfg-err">${fieldError}</div>` : nothing;

  const isBool = field.type === "boolean" || field.selector?.boolean !== undefined;
  if (isBool) {
    return html`
      <div class="ha-cfg-toggle-card">
        <div class="ha-cfg-toggle-top">
          <div style="display:flex;align-items:center;gap:8px;min-width:0">
            <span class="ha-cfg-label">${label}</span>
            ${infoBtn}
          </div>
          <label class="ha-switch">
            <input
              type="checkbox"
              .checked=${Boolean(value)}
              @change=${(e: Event) => onValueChange(field.name, (e.target as HTMLInputElement).checked)}
            />
            <span class="ha-switch-track"></span>
          </label>
        </div>
        ${infoBox}
        ${errEl}
      </div>
    `;
  }

  const selectCfg = field.selector?.select;
  const selectOpts = field.options ?? selectCfg?.options;
  if (selectOpts) {
    const normalized: Array<[string, string]> = Array.isArray(selectOpts)
      ? selectOpts.map((o: any) =>
          Array.isArray(o)
            ? [String(o[0]), String(o[1])]
            : o && typeof o === "object" && "value" in o
              ? [String(o.value), String(o.label ?? o.value)]
              : [String(o), String(o)],
        )
      : Object.entries(selectOpts).map(([k, v]) => [k, String(v)]);

    if (selectCfg?.multiple) {
      const selected = Array.isArray(value) ? value.map(String) : [];
      return html`
        <div class="ha-cfg-field">
          <div class="ha-cfg-label-row">
            <label class="ha-cfg-label">${label}</label>
            ${infoBtn}
          </div>
          ${infoBox}
          <div class="ha-cfg-pills">
            ${normalized.map(([val, lbl]) => {
              const active = selected.includes(val);
              return html`
                <button
                  type="button"
                  class="ha-cfg-pill-opt ${active ? "active" : ""}"
                  @click=${() => {
                    const next = active ? selected.filter((s) => s !== val) : [...selected, val];
                    onValueChange(field.name, next);
                  }}
                >
                  ${lbl}
                </button>
              `;
            })}
          </div>
          ${errEl}
        </div>
      `;
    }

    if (normalized.length > 0 && normalized.length <= 4) {
      const current = String(value ?? "");
      return html`
        <div class="ha-cfg-field">
          <div class="ha-cfg-label-row">
            <label class="ha-cfg-label">${label}</label>
            ${infoBtn}
          </div>
          ${infoBox}
          <div class="ha-cfg-pills">
            ${normalized.map(
              ([val, lbl]) => html`
                <button
                  type="button"
                  class="ha-cfg-pill-opt ${current === val ? "active" : ""}"
                  @click=${() => onValueChange(field.name, val)}
                >
                  ${lbl}
                </button>
              `,
            )}
          </div>
          ${errEl}
        </div>
      `;
    }

    return html`
      <div class="ha-cfg-field">
        <div class="ha-cfg-label-row">
          <label class="ha-cfg-label">${label}</label>
          ${infoBtn}
        </div>
        ${infoBox}
        <select
          class="ha-cfg-select"
          .value=${String(value ?? "")}
          @change=${(e: Event) => onValueChange(field.name, (e.target as HTMLSelectElement).value)}
        >
          ${normalized.map(([val, lbl]) => html`<option value=${val} ?selected=${String(value ?? "") === val}>${lbl}</option>`)}
        </select>
        ${errEl}
      </div>
    `;
  }

  if (field.selector?.entity && opts?.hass?.states) {
    const domainFilter = field.selector.entity.domain;
    const entityIds = Object.keys(opts.hass.states)
      .filter((eid) => !domainFilter || eid.startsWith(`${domainFilter}.`))
      .sort();
    return html`
      <div class="ha-cfg-field">
        <div class="ha-cfg-label-row">
          <label class="ha-cfg-label">${label}</label>
          ${infoBtn}
        </div>
        ${infoBox}
        <select
          class="ha-cfg-select"
          .value=${String(value ?? "")}
          @change=${(e: Event) => onValueChange(field.name, (e.target as HTMLSelectElement).value)}
        >
          <option value="">— Select Entity —</option>
          ${entityIds.map((eid) => {
            const fname = opts.hass?.states?.[eid]?.attributes?.friendly_name;
            return html`<option value=${eid} ?selected=${String(value ?? "") === eid}>${fname ? `${fname} (${eid})` : eid}</option>`;
          })}
        </select>
        ${errEl}
      </div>
    `;
  }

  const numCfg = field.selector?.number;
  const isNum = field.type === "integer" || field.type === "float" || Boolean(numCfg);
  if (isNum) {
    const min = numCfg?.min ?? field.valueMin;
    const max = numCfg?.max ?? field.valueMax;
    const step = numCfg?.step ?? (field.type === "float" ? 0.1 : 1);
    const unit = numCfg?.unit_of_measurement;
    const hasRange = min !== undefined && max !== undefined && max > min;
    const numVal = Number(value ?? min ?? 0);
    return html`
      <div class="ha-cfg-field">
        <div class="ha-cfg-label-row">
          <label class="ha-cfg-label">${label}${unit ? ` (${unit})` : ""}</label>
          ${infoBtn}
        </div>
        ${infoBox}
        <div class="ha-cfg-range-row">
          ${hasRange
            ? html`
                <input
                  type="range"
                  min=${min}
                  max=${max}
                  step=${step}
                  .value=${String(numVal)}
                  @input=${(e: Event) => onValueChange(field.name, Number((e.target as HTMLInputElement).value))}
                />
              `
            : nothing}
          <input
            class="ha-cfg-input"
            style=${hasRange ? "max-width:110px" : ""}
            type="number"
            min=${min ?? nothing}
            max=${max ?? nothing}
            step=${step}
            .value=${String(value ?? "")}
            @input=${(e: Event) => {
              const raw = (e.target as HTMLInputElement).value;
              onValueChange(field.name, raw === "" ? 0 : Number(raw));
            }}
          />
        </div>
        ${errEl}
      </div>
    `;
  }

  if (field.selector?.object !== undefined) {
    const jsonText = typeof value === "string" ? value : JSON.stringify(value ?? {}, null, 2);
    return html`
      <div class="ha-cfg-field">
        <div class="ha-cfg-label-row">
          <label class="ha-cfg-label">${label}</label>
          ${infoBtn}
        </div>
        ${infoBox}
        <textarea
          class="ha-cfg-textarea"
          rows="4"
          .value=${jsonText}
          @change=${(e: Event) => {
            const raw = (e.target as HTMLTextAreaElement).value;
            try {
              onValueChange(field.name, JSON.parse(raw));
            } catch {
              onValueChange(field.name, raw);
            }
          }}
        ></textarea>
        ${errEl}
      </div>
    `;
  }

  if (field.selector?.text?.multiline) {
    return html`
      <div class="ha-cfg-field">
        <div class="ha-cfg-label-row">
          <label class="ha-cfg-label">${label}</label>
          ${infoBtn}
        </div>
        ${infoBox}
        <textarea
          class="ha-cfg-textarea"
          rows="3"
          .value=${String(value ?? "")}
          @input=${(e: Event) => onValueChange(field.name, (e.target as HTMLTextAreaElement).value)}
        ></textarea>
        ${errEl}
      </div>
    `;
  }

  const isSecret =
    field.selector?.text?.type === "password" ||
    /token|password|secret|api_key|passphrase/i.test(field.name);
  const revealed = Boolean(state.revealedSecrets?.[field.name]);
  return html`
    <div class="ha-cfg-field">
      <div class="ha-cfg-label-row">
        <label class="ha-cfg-label">${label}</label>
        ${infoBtn}
      </div>
      ${infoBox}
      <div style="display:flex;gap:6px;align-items:center">
        <input
          class="ha-cfg-input"
          type=${isSecret && !revealed ? "password" : "text"}
          .value=${String(value ?? "")}
          @input=${(e: Event) => onValueChange(field.name, (e.target as HTMLInputElement).value)}
        />
        ${isSecret && opts?.onToggleSecret
          ? html`
              <button
                type="button"
                class="ha-ui-btn"
                style="padding:8px 10px;font-size:0.76rem"
                @click=${() => opts.onToggleSecret?.(field.name)}
              >
                ${revealed ? "Hide" : "Show"}
              </button>
            `
          : nothing}
      </div>
      ${errEl}
    </div>
  `;
}
