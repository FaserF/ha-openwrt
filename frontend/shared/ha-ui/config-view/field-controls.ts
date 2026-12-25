import { html, nothing, type TemplateResult } from "lit";
import type { ConfigViewRenderOptions, ConfigViewState, HaSchemaField } from "./types";

export interface FieldControlContext {
  field: HaSchemaField;
  value: unknown;
  state: ConfigViewState;
  labelEl: TemplateResult;
  infoBtn: TemplateResult | typeof nothing;
  infoBox: TemplateResult | typeof nothing;
  errEl: TemplateResult | typeof nothing;
  invalid: "true" | "false";
  de: boolean;
  onValueChange: (key: string, val: unknown) => void;
  opts?: ConfigViewRenderOptions;
}

export function renderSelectField(
  ctx: FieldControlContext,
  selectOpts: unknown,
  multiple?: boolean,
): TemplateResult {
  const { field, value, labelEl, infoBtn, infoBox, errEl, invalid, onValueChange } = ctx;
  const normalized: Array<[string, string]> = Array.isArray(selectOpts)
    ? selectOpts.map((o: any) =>
        Array.isArray(o)
          ? [String(o[0]), String(o[1])]
          : o && typeof o === "object" && "value" in o
            ? [String(o.value), String(o.label ?? o.value)]
            : [String(o), String(o)],
      )
    : Object.entries(selectOpts as Record<string, unknown>).map(([k, v]) => [k, String(v)]);

  if (multiple) {
    const selected = Array.isArray(value) ? value.map(String) : [];
    return html`
      <div class="ha-cfg-field">
        <div class="ha-cfg-label-row">${labelEl}${infoBtn}</div>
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
        <div class="ha-cfg-label-row">${labelEl}${infoBtn}</div>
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
      <div class="ha-cfg-label-row">${labelEl}${infoBtn}</div>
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

export function renderEntityField(ctx: FieldControlContext): TemplateResult {
  const { field, value, labelEl, infoBtn, infoBox, errEl, invalid, de, onValueChange, opts } = ctx;
  const domainFilter = field.selector?.entity?.domain;
  const allowedDomains = Array.isArray(domainFilter)
    ? domainFilter.map(String)
    : domainFilter
      ? [String(domainFilter)]
      : null;
  const entityIds = Object.keys(opts?.hass?.states ?? {})
    .filter((eid) => !allowedDomains || allowedDomains.some((d) => eid.startsWith(`${d}.`)))
    .sort();
  return html`
    <div class="ha-cfg-field">
      <div class="ha-cfg-label-row">${labelEl}${infoBtn}</div>
      ${infoBox}
      <select
        class="ha-cfg-select"
        aria-invalid=${invalid}
        .value=${String(value ?? "")}
        @change=${(e: Event) => onValueChange(field.name, (e.target as HTMLSelectElement).value)}
      >
        <option value="">${de ? "— Entität wählen —" : "— Select Entity —"}</option>
        ${entityIds.map((eid) => {
          const fname = opts?.hass?.states?.[eid]?.attributes?.friendly_name;
          return html`<option value=${eid} ?selected=${String(value ?? "") === eid}>${fname ? `${fname} (${eid})` : eid}</option>`;
        })}
      </select>
      ${errEl}
    </div>
  `;
}

export function renderNumberField(ctx: FieldControlContext, label: string, requiredEl: TemplateResult): TemplateResult {
  const { field, value, infoBtn, infoBox, errEl, invalid, onValueChange } = ctx;
  const numCfg = field.selector?.number;
  const min = numCfg?.min ?? field.valueMin;
  const max = numCfg?.max ?? field.valueMax;
  const step = numCfg?.step ?? (field.type === "float" ? 0.1 : 1);
  const unit = numCfg?.unit_of_measurement;
  const hasRange = min !== undefined && max !== undefined && max > min;
  const numVal = Number(value ?? min ?? 0);
  return html`
    <div class="ha-cfg-field">
      <div class="ha-cfg-label-row"><span class="ha-cfg-label">${label}${unit ? ` (${unit})` : ""}${requiredEl}</span>${infoBtn}</div>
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

export function renderJsonField(ctx: FieldControlContext): TemplateResult {
  const { field, value, labelEl, infoBtn, infoBox, errEl, invalid, de, onValueChange } = ctx;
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
      <div class="ha-cfg-label-row">${labelEl}${infoBtn}</div>
      ${infoBox}
      <textarea
        class="ha-cfg-textarea"
        aria-invalid=${jsonInvalid || invalid === "true" ? "true" : "false"}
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
