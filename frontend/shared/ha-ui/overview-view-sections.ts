import { html, nothing, type TemplateResult } from "lit";
import type { HaRepoMeta } from "../vite-repo-meta";
import { type HaStatusTone, renderStatusPill } from "./primitives";
import type {
  AutoOverviewCallbacks,
  AutoOverviewState,
  HaEntityRegistryEntry,
  HaStateObj,
  OverviewHassApi,
} from "./overview-view";

function stateTone(stateVal: string, platform: string): HaStatusTone {
  const s = stateVal.toLowerCase();
  if (s === "unavailable" || s === "unknown" || s === "error" || s === "problem") return "neg";
  if (s === "on" || s === "connected" || s === "ok" || s === "home" || s === "active") return "pos";
  if (s === "off" || s === "idle" || s === "standby" || s === "not_home") return "neutral";
  if (platform === "update" && s === "on") return "warn";
  return "accent";
}

function formatAttrValue(val: unknown): string {
  if (val === null || val === undefined) return "—";
  if (typeof val === "object") {
    try {
      return JSON.stringify(val, null, 2);
    } catch {
      return String(val);
    }
  }
  return String(val);
}

async function triggerEntityAction(
  hass: OverviewHassApi,
  entityId: string,
  service: string,
  data: Record<string, unknown>,
  cb: AutoOverviewCallbacks,
): Promise<void> {
  if (!hass.callService) return;
  const [entDomain] = entityId.split(".");
  cb.onStateChange({ busyEntityId: entityId });
  try {
    await hass.callService(entDomain, service, { entity_id: entityId, ...data });
    cb.onNotify?.(`Updated ${entityId}`);
  } catch (err) {
    cb.onNotify?.(err instanceof Error ? err.message : String(err), true);
  } finally {
    cb.onStateChange({ busyEntityId: undefined });
  }
}

function openHaMoreInfo(host: EventTarget | null, entityId: string): void {
  if (!host) return;
  host.dispatchEvent(
    new CustomEvent("hass-more-info", {
      detail: { entityId },
      bubbles: true,
      composed: true,
    }),
  );
}

async function copyEntityId(entityId: string, cb: AutoOverviewCallbacks): Promise<void> {
  try {
    await navigator.clipboard?.writeText(entityId);
    cb.onNotify?.(`Copied ${entityId}`);
  } catch {
    cb.onNotify?.(entityId);
  }
}

function renderEntityControl(
  hass: OverviewHassApi,
  st: HaStateObj | undefined,
  entityId: string,
  platform: string,
  busy: boolean,
  cb: AutoOverviewCallbacks,
): TemplateResult | typeof nothing {
  if (!st || !hass.callService || st.state === "unavailable") return nothing;
  const [entDomain] = entityId.split(".");
  if (entDomain === "switch" || entDomain === "light" || entDomain === "input_boolean") {
    const isOn = st.state === "on";
    return html`
      <button
        class="ha-ov-inline-btn"
        ?disabled=${busy}
        @click=${() => void triggerEntityAction(hass, entityId, isOn ? "turn_off" : "turn_on", {}, cb)}
      >
        ${isOn ? "Turn Off" : "Turn On"}
      </button>
    `;
  }
  if (entDomain === "button" || entDomain === "input_button") {
    return html`
      <button
        class="ha-ov-inline-btn"
        ?disabled=${busy}
        @click=${() => void triggerEntityAction(hass, entityId, "press", {}, cb)}
      >
        Press
      </button>
    `;
  }
  if (entDomain === "select" && Array.isArray(st.attributes?.options)) {
    const opts = st.attributes.options as string[];
    return html`
      <select
        class="ha-ov-inline-input"
        .value=${st.state}
        ?disabled=${busy}
        @change=${(e: Event) =>
          void triggerEntityAction(hass, entityId, "select_option", { option: (e.target as HTMLSelectElement).value }, cb)}
      >
        ${opts.map((o) => html`<option value=${o} ?selected=${o === st.state}>${o}</option>`)}
      </select>
    `;
  }
  if (entDomain === "number") {
    const min = Number(st.attributes?.min ?? 0);
    const max = Number(st.attributes?.max ?? 100);
    const step = Number(st.attributes?.step ?? 1);
    return html`
      <input
        class="ha-ov-inline-input"
        type="number"
        min=${min}
        max=${max}
        step=${step}
        .value=${st.state}
        ?disabled=${busy}
        @change=${(e: Event) =>
          void triggerEntityAction(hass, entityId, "set_value", { value: Number((e.target as HTMLInputElement).value) }, cb)}
      />
    `;
  }
  void platform;
  return nothing;
}

export function renderOverviewKpis(
  state: AutoOverviewState,
  deviceCount: number,
  issueCount: number,
  cb: AutoOverviewCallbacks,
): TemplateResult {
  return html`
    <div class="ha-ov-kpi-row">
      <div class="ha-ov-kpi">
        <div class="ha-hero-eyebrow">Entities</div>
        <div class="ha-ov-kpi-val">${state.entities.length}</div>
      </div>
      <div class="ha-ov-kpi">
        <div class="ha-hero-eyebrow">Devices</div>
        <div class="ha-ov-kpi-val">${deviceCount || 1}</div>
      </div>
      <div class="ha-ov-kpi">
        <div class="ha-hero-eyebrow">Active</div>
        <div class="ha-ov-kpi-val" style="color:var(--pos)">${Math.max(0, state.entities.length - issueCount)}</div>
      </div>
      <div class="ha-ov-kpi" style="cursor:pointer" @click=${() => cb.onStateChange({ onlyIssues: !state.onlyIssues })}>
        <div class="ha-hero-eyebrow">${state.onlyIssues ? "Filter: Issues" : "Issues"}</div>
        <div class="ha-ov-kpi-val" style="color:${issueCount ? "var(--warn)" : "var(--muted)"}">${issueCount}</div>
      </div>
    </div>
  `;
}

function renderEntityRow(
  hass: OverviewHassApi | undefined,
  states: Record<string, HaStateObj>,
  ent: HaEntityRegistryEntry,
  state: AutoOverviewState,
  cb: AutoOverviewCallbacks,
): TemplateResult {
  const st = states[ent.entity_id];
  const entDomain = ent.entity_id.split(".")[0] || "entity";
  const label = String(st?.attributes?.friendly_name || ent.name || ent.original_name || ent.entity_id);
  const stateText = st ? String(st.state) : "unknown";
  const unit = st?.attributes?.unit_of_measurement ? ` ${st.attributes.unit_of_measurement}` : "";
  const expanded = Boolean(state.expandedEntityIds[ent.entity_id]);
  const attrEntries = Object.entries(st?.attributes ?? {}).filter(
    ([k]) => k !== "friendly_name" && k !== "icon",
  );
  return html`
    <div class="ha-ov-ent-row">
      <div class="ha-ov-ent-main">
        <div class="ha-ov-ent-info" style="cursor:pointer" @click=${(e: Event) => openHaMoreInfo(e.currentTarget, ent.entity_id)}>
          <div class="ha-ov-ent-name">${label}</div>
          <div class="ha-ov-ent-id">${ent.entity_id}</div>
        </div>
        <div class="ha-ov-ent-actions">
          ${hass ? renderEntityControl(hass, st, ent.entity_id, entDomain, state.busyEntityId === ent.entity_id, cb) : nothing}
          ${renderStatusPill(`${stateText}${unit}`, stateTone(stateText, entDomain))}
          <button
            class="ha-ov-inline-btn"
            title="Copy Entity ID"
            @click=${() => void copyEntityId(ent.entity_id, cb)}
          >
            Copy ID
          </button>
          <button
            class="ha-ov-inline-btn"
            title="Open HA History & More Info"
            @click=${(e: Event) => openHaMoreInfo(e.currentTarget, ent.entity_id)}
          >
            Details
          </button>
          <button
            class="ha-ov-inline-btn"
            title="Inspect Attributes"
            aria-expanded=${expanded ? "true" : "false"}
            @click=${() =>
              cb.onStateChange({
                expandedEntityIds: { ...state.expandedEntityIds, [ent.entity_id]: !expanded },
              })}
          >
            ${expanded ? "Hide Attrs" : `Attrs (${attrEntries.length})`}
          </button>
        </div>
      </div>
      ${expanded
        ? html`
            <div class="ha-ov-attr-box">
              ${attrEntries.length
                ? html`
                    <div class="ha-ov-attr-grid">
                      ${attrEntries.map(
                        ([k, v]) => html`
                          <div class="ha-ov-attr-item">
                            <span class="ha-ov-attr-k">${k}</span>
                            <span class="ha-ov-attr-v">${formatAttrValue(v)}</span>
                          </div>
                        `,
                      )}
                    </div>
                  `
                : html`<div style="font-size:0.78rem;color:var(--muted)">No extra attributes reported.</div>`}
            </div>
          `
        : nothing}
    </div>
  `;
}

export function renderDeviceGroupCard(
  hass: OverviewHassApi | undefined,
  meta: HaRepoMeta,
  state: AutoOverviewState,
  states: Record<string, HaStateObj>,
  devId: string,
  items: HaEntityRegistryEntry[],
  cb: AutoOverviewCallbacks,
): TemplateResult {
  const dev = devId !== "__integration__" ? state.devices[devId] : undefined;
  const devTitle = dev ? dev.name_by_user || dev.name || dev.model || "Device" : `${meta.name} Entities`;
  const devMetaParts = dev
    ? [dev.manufacturer, dev.model, dev.sw_version ? `FW ${dev.sw_version}` : ""].filter(Boolean)
    : [`${items.length} ungrouped entity(s)`];
  return html`
    <div class="ha-glass-card">
      <div class="ha-ov-dev-head">
        <div>
          <strong style="font-size:0.96rem">${devTitle}</strong>
          <div class="ha-ov-dev-meta">${devMetaParts.join(" • ") || "Integration Device"}</div>
        </div>
        ${renderStatusPill(`${items.length} entities`, "neutral")}
      </div>
      <div class="ha-ov-ent-list">
        ${items.map((ent) => renderEntityRow(hass, states, ent, state, cb))}
      </div>
    </div>
  `;
}
