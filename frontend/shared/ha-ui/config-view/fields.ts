import { html, nothing, type TemplateResult } from "lit";
import type { HaRepoMeta } from "../../vite-repo-meta";
import { resolveFlowError, resolveFlowLocale } from "./api";
import {
  renderEntityField,
  renderJsonField,
  renderNumberField,
  renderSelectField,
  type FieldControlContext,
} from "./field-controls";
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
  const { label, description } = resolveFieldMeta(field.name, stepId, opts?.meta, domain, state.liveTranslations);
  const reqEl = field.required === true && !field.optional ? html`<span class="ha-cfg-req" aria-hidden="true">*</span>` : html``;
  const labelEl = html`<span class="ha-cfg-label">${label}${reqEl}</span>`;
  const infoOpen = Boolean(state.openInfoKeys?.[field.name]);
  const infoBtn = renderInfoTrigger(field.name, infoOpen, locale, opts?.onToggleInfo);
  const infoBox = renderFieldInfoBlock(field, description, infoOpen, locale, opts);
  const translatedErr = fieldError ? resolveFlowError(domain, fieldError, state.liveTranslations, locale) : undefined;
  const errEl = translatedErr ? html`<div class="ha-cfg-err" role="alert">${translatedErr}</div>` : nothing;
  const invalid: "true" | "false" = translatedErr ? "true" : "false";
  const ctx: FieldControlContext = { field, value, state, labelEl, infoBtn, infoBox, errEl, invalid, de, onValueChange, opts };

  if (field.type === "boolean" || field.selector?.boolean !== undefined) {
    return html`
      <div class="ha-cfg-toggle-card">
        <div class="ha-cfg-toggle-top">
          <div style="display:flex;align-items:center;gap:8px;min-width:0">${labelEl}${infoBtn}</div>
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

  const selectOpts = field.options ?? field.selector?.select?.options;
  if (selectOpts) return renderSelectField(ctx, selectOpts, field.selector?.select?.multiple);
  if (field.selector?.entity !== undefined && opts?.hass?.states) return renderEntityField(ctx);
  if (field.type === "integer" || field.type === "float" || Boolean(field.selector?.number)) {
    return renderNumberField(ctx, label, reqEl);
  }
  if (field.selector?.object !== undefined) return renderJsonField(ctx);

  if (field.selector?.text?.multiline) {
    return html`
      <div class="ha-cfg-field">
        <div class="ha-cfg-label-row">${labelEl}${infoBtn}</div>
        ${infoBox}
        <textarea class="ha-cfg-textarea" aria-invalid=${invalid} rows="3" .value=${String(value ?? "")}
          @input=${(e: Event) => onValueChange(field.name, (e.target as HTMLTextAreaElement).value)}></textarea>
        ${errEl}
      </div>
    `;
  }

  if (field.selector?.time !== undefined || field.selector?.date !== undefined) {
    const pickerType = field.selector?.time !== undefined ? "time" : "date";
    return html`
      <div class="ha-cfg-field">
        <div class="ha-cfg-label-row">${labelEl}${infoBtn}</div>
        ${infoBox}
        <input class="ha-cfg-input" aria-invalid=${invalid} type=${pickerType} .value=${String(value ?? "")}
          @input=${(e: Event) => onValueChange(field.name, (e.target as HTMLInputElement).value)} />
        ${errEl}
      </div>
    `;
  }

  const textType = field.selector?.text?.type;
  const isSecret = textType === "password" || /token|password|secret|api_key|passphrase/i.test(field.name);
  const revealed = Boolean(state.revealedSecrets?.[field.name]);
  const inputType = isSecret && !revealed ? "password" : textType === "url" || textType === "email" ? textType : "text";
  return html`
    <div class="ha-cfg-field">
      <div class="ha-cfg-label-row">${labelEl}${infoBtn}</div>
      ${infoBox}
      <div style="display:flex;gap:6px;align-items:center">
        <input class="ha-cfg-input" aria-invalid=${invalid} type=${inputType} autocomplete=${isSecret ? "new-password" : "off"}
          .value=${String(value ?? "")}
          @input=${(e: Event) => onValueChange(field.name, (e.target as HTMLInputElement).value)} />
        ${isSecret && opts?.onToggleSecret
          ? html`
              <button type="button" class="ha-ui-btn" style="min-height:var(--faserf-tap-min,44px);padding:8px 12px;font-size:0.76rem;flex-shrink:0"
                @click=${() => opts.onToggleSecret?.(field.name)}>
                ${revealed ? (de ? "Verbergen" : "Hide") : (de ? "Anzeigen" : "Show")}
              </button>
            `
          : nothing}
      </div>
      ${errEl}
    </div>
  `;
}
