import { html, nothing, type TemplateResult } from "lit";
import "@faserf/ui-core";
import { applyTheme, getStoredThemeState, type FaserfThemePreference } from "@faserf/ui-core/theme";
import { renderEmptyState, renderHeroCard, renderSkeletonRows, renderStatusPill } from "../primitives";
import { prettifyFieldName, renderSchemaField } from "./fields";
import type { ConfigViewRenderOptions, ConfigViewState, HaOptionsFlowStep } from "./types";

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

export function renderConfigView(
  domain: string,
  state: ConfigViewState,
  onValueChange: (key: string, val: unknown) => void,
  onSubmit: () => void,
  onReload: (entryId?: string) => void,
  host?: HTMLElement,
  opts?: ConfigViewRenderOptions,
): TemplateResult {
  const themeState = getStoredThemeState(host);
  const appearanceCard = host
    ? html`
        <div class="ha-glass-card">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">
            <div>
              <div class="ha-hero-eyebrow">Appearance (This Device)</div>
              <div style="font-size:0.82rem;color:var(--muted);margin-top:2px">Choose your preferred color theme.</div>
            </div>
            <faserf-theme-switch
              .theme=${themeState.theme as FaserfThemePreference}
              .oled=${themeState.oled}
              @change=${(e: CustomEvent<{ theme: FaserfThemePreference; oled: boolean }>) => {
                applyTheme(e.detail.theme, e.detail.oled, { root: host, persist: true });
                (host as HTMLElement & { requestUpdate?: () => void }).requestUpdate?.();
              }}
            ></faserf-theme-switch>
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
          : flow?.type === "show_progress"
            ? renderEmptyState({
                title: "Operation In Progress",
                subtitle: flow.progress_action
                  ? `Step: ${prettifyFieldName(flow.progress_action)}`
                  : "Home Assistant is applying this configuration step...",
                actionLabel: "Check Progress",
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
