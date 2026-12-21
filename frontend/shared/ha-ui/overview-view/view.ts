import { html, nothing, type TemplateResult } from "lit";
import type { HaRepoMeta } from "../../vite-repo-meta";
import { renderSearchFilterBar } from "../controls";
import { renderEmptyState, renderHeroCard, renderSkeletonCards, renderStatusPill } from "../primitives";
import {
  copyEntityId,
  formatAttrValue,
  openHaMoreInfo,
  stateTone,
  triggerEntityAction,
} from "./helpers";
import type {
  AutoOverviewCallbacks,
  AutoOverviewSlots,
  AutoOverviewState,
  HaEntityRegistryEntry,
  HaStateObj,
  OverviewHassApi,
} from "./types";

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

export function renderAutoOverview(
  hass: OverviewHassApi | undefined,
  meta: HaRepoMeta,
  state: AutoOverviewState,
  cb: AutoOverviewCallbacks,
  slots?: AutoOverviewSlots,
): TemplateResult {
  if (state.loading && !state.entities.length) {
    return html`<div class="ha-tab-enter">${slots?.headerSlot ?? nothing}${renderSkeletonCards(3, 92)}</div>`;
  }
  if (state.error) {
    return renderEmptyState({
      title: "Could not load integration entities",
      subtitle: state.error,
      actionLabel: "Retry",
      onAction: cb.onReload,
    });
  }

  const states = hass?.states ?? {};
  const q = state.query.trim().toLowerCase();
  const platforms = new Set<string>();
  let issueCount = 0;

  for (const ent of state.entities) {
    const domain = ent.entity_id.split(".")[0] || "entity";
    platforms.add(domain);
    const stVal = states[ent.entity_id]?.state ?? "unknown";
    if (stVal === "unavailable" || stVal === "unknown") issueCount++;
  }

  const filtered = state.entities.filter((ent) => {
    const entDomain = ent.entity_id.split(".")[0] || "entity";
    if (state.platformFilter !== "all" && entDomain !== state.platformFilter) return false;
    const st = states[ent.entity_id];
    const stVal = st?.state ?? "unknown";
    if (state.onlyIssues && stVal !== "unavailable" && stVal !== "unknown") return false;
    if (!q) return true;
    const fname = String(st?.attributes?.friendly_name || ent.name || ent.original_name || "").toLowerCase();
    return ent.entity_id.toLowerCase().includes(q) || fname.includes(q) || stVal.toLowerCase().includes(q);
  });

  const grouped = new Map<string, HaEntityRegistryEntry[]>();
  for (const ent of filtered) {
    const key = ent.device_id || "__integration__";
    const list = grouped.get(key) ?? [];
    list.push(ent);
    grouped.set(key, list);
  }

  const filterChips = [
    { id: "all", label: "All", count: state.entities.length },
    ...Array.from(platforms)
      .sort()
      .map((p) => ({
        id: p,
        label: p.replace(/_/g, " "),
        count: state.entities.filter((e) => e.entity_id.startsWith(`${p}.`)).length,
      })),
  ];

  const deviceCount = new Set(state.entities.map((e) => e.device_id).filter(Boolean)).size;

  return html`
    <div class="ha-tab-enter">
      ${slots?.headerSlot ??
      renderHeroCard({
        eyebrow: meta.domain,
        value: meta.name,
        subtitle: `v${meta.version} • ${state.entities.length} entities across ${deviceCount || 1} device(s)`,
        badge: renderStatusPill(issueCount === 0 ? "Healthy" : `${issueCount} Attention`, issueCount === 0 ? "pos" : "warn"),
        actions: html`
          <button class="ha-ui-btn" @click=${cb.onReload}>Refresh</button>
          ${cb.onOpenSettings
            ? html`<button class="ha-ui-btn primary" @click=${cb.onOpenSettings}>Settings</button>`
            : nothing}
        `,
      })}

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

      ${slots?.beforeDevicesSlot ?? nothing}

      ${renderSearchFilterBar({
        query: state.query,
        placeholder: "Search entities, states, or IDs...",
        onQueryChange: (query) => cb.onStateChange({ query }),
        chips: filterChips,
        activeChip: state.platformFilter,
        onChipChange: (platformFilter) => cb.onStateChange({ platformFilter }),
      })}

      ${!filtered.length
        ? renderEmptyState({
            title: state.entities.length ? "No matching entities" : "No entities registered yet",
            subtitle: state.entities.length
              ? "Try clearing the search query or platform filter."
              : `Configure ${meta.name} in Settings to add devices and entities.`,
            actionLabel: state.entities.length ? "Clear Filters" : cb.onOpenSettings ? "Open Settings" : undefined,
            onAction: state.entities.length
              ? () => cb.onStateChange({ query: "", platformFilter: "all", onlyIssues: false })
              : cb.onOpenSettings,
          })
        : Array.from(grouped.entries()).map(([devId, items]) => {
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
                  ${items.map((ent) => {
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
                  })}
                </div>
              </div>
            `;
          })}

      ${slots?.afterDevicesSlot ?? nothing}
    </div>
  `;
}
