import { html, nothing, type TemplateResult } from "lit";
import type { HaRepoMeta } from "../../vite-repo-meta";
import { resolveFlowError, resolveFlowLocale } from "./api";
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
      ? liveTranslations?.[`component.${domain}.options.step.${stepId}.data.${fieldName}`] ||
        liveTranslations?.[`component.${domain}.config.step.${stepId}.data.${fieldName}`]
      : undefined;
  const liveDesc =
    domain && stepId
      ? liveTranslations?.[`component.${domain}.options.step.${stepId}.data_description.${fieldName}`] ||
        liveTranslations?.[`component.${domain}.config.step.${stepId}.data_description.${fieldName}`]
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
  locale: "en" | "de",
  opts?: ConfigViewRenderOptions,
): TemplateResult | typeof nothing {
  if (!isOpen) return nothing;
  const de = locale === "de";
  const meta = opts?.meta;
  const constraints: string[] = [`${de ? "Typ" : "Type"}: ${field.type || "custom"}`];
  if (field.default !== undefined && field.default !== "") {
    constraints.push(`${de ? "Standard" : "Default"}: ${String(field.default)}`);
  }
  const minVal = field.selector?.number?.min ?? field.valueMin;
  const maxVal = field.selector?.number?.max ?? field.valueMax;
  if (minVal !== undefined || maxVal !== undefined) {
    constraints.push(`${de ? "Bereich" : "Range"}: ${minVal ?? "—"} .. ${maxVal ?? "—"}`);
  }
  return html`
    <div class="ha-cfg-info-box">
      <div>${description || (de ? "Keine detaillierte Beschreibung für diese Einstellung hinterlegt." : "No detailed inline description configured for this setting.")}</div>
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
                ${de ? "README & Konfig öffnen" : "Open README & Config"}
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
  locale: "en" | "de",
  onToggle?: (key: string) => void,
): TemplateResult | typeof nothing {
  if (!onToggle) return nothing;
  const label = locale === "de" ? "Details & Dokumentation anzeigen" : "Show setting details & documentation";
  return html`
    <button
      type="button"
      class="ha-cfg-info-btn ${isOpen ? "active" : ""}"
      title=${label}
      aria-label=${label}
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

function renderLabel(label: string, field: HaSchemaField): TemplateResult {
  const req = field.required === true && !field.optional;
  return html`<span class="ha-cfg-label">${label}${req ? html`<span class="ha-cfg-req" aria-hidden="true">*</span>` : nothing}</span>`;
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
  const domain = opts?.meta?.domain ?? "";
  const locale = resolveFlowLocale(opts?.locale, opts?.hass);
  const de = locale === "de";
  const { label, description } = resolveFieldMeta(
    field.name,
    stepId,
    opts?.meta,
    domain,
    state.liveTranslations,
  );
  const infoOpen = Boolean(state.openInfoKeys?.[field.name]);
  const infoBtn = renderInfoTrigger(field.name, infoOpen, locale, opts?.onToggleInfo);
  const infoBox = renderFieldInfoBlock(field, description, infoOpen, locale, opts);
  const translatedErr = fieldError
    ? resolveFlowError(domain, fieldError, state.liveTranslations, locale)
    : undefined;
  const errEl = translatedErr ? html`<div class="ha-cfg-err" role="alert">${translatedErr}</div>` : nothing;
  const invalid = translatedErr ? "true" : "false";

  const isBool = field.type === "boolean" || field.selector?.boolean !== undefined;
  if (isBool) {
    return html`
      <div class="ha-cfg-toggle-card">
        <div class="ha-cfg-toggle-top">
          <div style="display:flex;align-items:center;gap:8px;min-width:0">
            ${renderLabel(label, field)}
            ${infoBtn}
          </div>
          <label class="ha-switch">
            <input
              type="checkbox"
              .checked=${Boolean(value)}
              aria-label=${label}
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
          <div class="ha-cfg-label-row">${renderLabel(label, field)}${infoBtn}</div>
          ${infoBox}
          <div class="ha-cfg-pills">
            ${normalized.map(([val, lbl]) => {
              const active = selected.includes(val);
              return html`
                <button
                  type="button"
                  class="ha-cfg-pill-opt ${active ? "active" : ""}"
                  aria-pressed=${active ? "true" : "false"}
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
          <div class="ha-cfg-label-row">${renderLabel(label, field)}${infoBtn}</div>
          ${infoBox}
          <div class="ha-cfg-pills">
            ${normalized.map(
              ([val, lbl]) => html`
                <button
                  type="button"
                  class="ha-cfg-pill-opt ${current === val ? "active" : ""}"
                  aria-pressed=${current === val ? "true" : "false"}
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
        <div class="ha-cfg-label-row">${renderLabel(label, field)}${infoBtn}</div>
        ${infoBox}
        <select
          class="ha-cfg-select"
          aria-invalid=${invalid}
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
        <div class="ha-cfg-label-row">${renderLabel(label, field)}${infoBtn}</div>
        ${infoBox}
        <select
          class="ha-cfg-select"
          aria-invalid=${invalid}
          .value=${String(value ?? "")}
          @change=${(e: Event) => onValueChange(field.name, (e.target as HTMLSelectElement).value)}
        >
          <option value="">${de ? "— Entität wählen —" : "— Select Entity —"}</option>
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
        <div class="ha-cfg-label-row">${renderLabel(`${label}${unit ? ` (${unit})` : ""}`, field)}${infoBtn}</div>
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
            aria-invalid=${invalid}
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
    let jsonInvalid = false;
    if (typeof value === "string" && value.trim()) {
      try {
        JSON.parse(value);
      } catch {
        jsonInvalid = true;
      }
    }
    return html`
      <div class="ha-cfg-field">
        <div class="ha-cfg-label-row">${renderLabel(label, field)}${infoBtn}</div>
        ${infoBox}
        <textarea
          class="ha-cfg-textarea"
          aria-invalid=${jsonInvalid || Boolean(translatedErr) ? "true" : "false"}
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
        ${jsonInvalid
          ? html`<div class="ha-cfg-err" role="alert">${de ? "Ungültiges JSON-Format." : "Invalid JSON syntax."}</div>`
          : nothing}
        ${errEl}
      </div>
    `;
  }

  if (field.selector?.text?.multiline) {
    return html`
      <div class="ha-cfg-field">
        <div class="ha-cfg-label-row">${renderLabel(label, field)}${infoBtn}</div>
        ${infoBox}
        <textarea
          class="ha-cfg-textarea"
          aria-invalid=${invalid}
          rows="3"
          .value=${String(value ?? "")}
          @input=${(e: Event) => onValueChange(field.name, (e.target as HTMLTextAreaElement).value)}
        ></textarea>
        ${errEl}
      </div>
    `;
  }

  if (field.selector?.time !== undefined) {
    return html`
      <div class="ha-cfg-field">
        <div class="ha-cfg-label-row">${renderLabel(label, field)}${infoBtn}</div>
        ${infoBox}
        <input
          class="ha-cfg-input"
          aria-invalid=${invalid}
          type="time"
          .value=${String(value ?? "")}
          @input=${(e: Event) => onValueChange(field.name, (e.target as HTMLInputElement).value)}
        />
        ${errEl}
      </div>
    `;
  }

  if (field.selector?.date !== undefined) {
    return html`
      <div class="ha-cfg-field">
        <div class="ha-cfg-label-row">${renderLabel(label, field)}${infoBtn}</div>
        ${infoBox}
        <input
          class="ha-cfg-input"
          aria-invalid=${invalid}
          type="date"
          .value=${String(value ?? "")}
          @input=${(e: Event) => onValueChange(field.name, (e.target as HTMLInputElement).value)}
        />
        ${errEl}
      </div>
    `;
  }

  const textType = field.selector?.text?.type;
  const isSecret =
    textType === "password" || /token|password|secret|api_key|passphrase/i.test(field.name);
  const revealed = Boolean(state.revealedSecrets?.[field.name]);
  const inputType = isSecret && !revealed
    ? "password"
    : textType === "url" || textType === "email"
      ? textType
      : "text";
  return html`
    <div class="ha-cfg-field">
      <div class="ha-cfg-label-row">${renderLabel(label, field)}${infoBtn}</div>
      ${infoBox}
      <div style="display:flex;gap:6px;align-items:center">
        <input
          class="ha-cfg-input"
          aria-invalid=${invalid}
          type=${inputType}
          autocomplete=${isSecret ? "new-password" : "off"}
          .value=${String(value ?? "")}
          @input=${(e: Event) => onValueChange(field.name, (e.target as HTMLInputElement).value)}
        />
        ${isSecret && opts?.onToggleSecret
          ? html`
              <button
                type="button"
                class="ha-ui-btn"
                style="min-height:var(--faserf-tap-min,44px);padding:8px 12px;font-size:0.76rem;flex-shrink:0"
                @click=${() => opts.onToggleSecret?.(field.name)}
              >
                ${revealed ? (de ? "Verbergen" : "Hide") : (de ? "Anzeigen" : "Show")}
              </button>
            `
          : nothing}
      </div>
      ${errEl}
    </div>
  `;
}
