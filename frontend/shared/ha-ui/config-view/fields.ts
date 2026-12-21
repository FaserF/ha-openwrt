import { html, nothing, type TemplateResult } from "lit";
import type { HaRepoMeta } from "../../vite-repo-meta";
import type { ConfigViewRenderOptions, ConfigViewState, HaSchemaField } from "./types";

export function prettifyFieldName(name: string): string {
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
                style="padding:4px 10px;font-size:0.74rem;min-height:var(--faserf-tap-min,44px)"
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
                style="padding:4px 10px;font-size:0.74rem;min-height:var(--faserf-tap-min,44px)"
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
      aria-label="Show setting details & documentation"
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

export function renderSchemaField(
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

  if (field.selector?.entity !== undefined && opts?.hass?.states) {
    const domainFilter = field.selector.entity?.domain;
    const allowedDomains = Array.isArray(domainFilter)
      ? domainFilter.map(String)
      : domainFilter
        ? [String(domainFilter)]
        : null;
    const entityIds = Object.keys(opts.hass.states)
      .filter((eid) => !allowedDomains || allowedDomains.some((d) => eid.startsWith(`${d}.`)))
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
                style="min-height:var(--faserf-tap-min,44px);padding:8px 12px;font-size:0.76rem"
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
