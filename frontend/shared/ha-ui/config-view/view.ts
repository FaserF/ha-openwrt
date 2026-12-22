import { html, nothing, type TemplateResult } from "lit";
import "@faserf/ui-core";
import { applyTheme, getStoredThemeState, type FaserfThemePreference } from "@faserf/ui-core/theme";
import { buildHaIntegrationUrl, navigateToHaPath } from "../panel-shell";
import { renderEmptyState, renderHeroCard, renderSkeletonRows, renderStatusPill } from "../primitives";
import {
  resolveFlowAbortReason,
  resolveFlowError,
  resolveFlowLocale,
  resolveFlowStepMeta,
  resolveMenuOptionMeta,
} from "./api";
import { prettifyFieldName, renderSchemaField } from "./fields";
import type { ConfigViewRenderOptions, ConfigViewState, HaOptionsFlowStep } from "./types";

function renderMenuStep(
  domain: string,
  flow: HaOptionsFlowStep,
  state: ConfigViewState,
  stepTitle: string,
  stepDescription: string | undefined,
  locale: "en" | "de",
  opts?: ConfigViewRenderOptions,
): TemplateResult {
  const de = locale === "de";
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
      ${renderStatusPill(de ? "Aktion wählen" : "Choose Action", "accent")}
    </div>
    <div class="ha-cfg-menu-grid">
      ${items.map(([id, fallbackLabel]) => {
        const meta = resolveMenuOptionMeta(domain, flow.step_id, id, fallbackLabel, state.liveTranslations);
        return html`
          <button
            type="button"
            class="ha-cfg-menu-card"
            @click=${() => opts?.onSelectMenu?.(id)}
          >
            <strong style="font-size:0.9rem">${meta.label}</strong>
            <span style="font-size:0.76rem;color:var(--muted)">
              ${meta.description || (de ? `${meta.label} öffnen →` : `Open ${meta.label} step →`)}
            </span>
          </button>
        `;
      })}
    </div>
    ${(state.stepHistory?.length ?? 0) > 1 && opts?.onBackStep
      ? html`
          <div class="ha-cfg-actions">
            <button type="button" class="ha-ui-btn" @click=${opts.onBackStep}>
              ← ${de ? "Zurück" : "Back"}
            </button>
          </div>
        `
      : nothing}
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
  const locale = resolveFlowLocale(opts?.locale, opts?.hass);
  const de = locale === "de";
  const goHa = (path: string) => {
    if (opts?.onNavigateHa) opts.onNavigateHa(path);
    else navigateToHaPath(path);
  };

  const themeState = getStoredThemeState(host);
  const appearanceBar = host
    ? html`
        <div class="ha-cfg-appearance-bar">
          <div class="ha-cfg-appearance-meta">
            <span>${de ? "Darstellung (dieses Gerät)" : "Appearance (this device)"}</span>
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
      `
    : nothing;

  if (state.loading) return html`${appearanceBar}${renderSkeletonRows(4, 54)}`;
  const entries = state.entries ?? [];
  if (!entries.length) {
    return html`${appearanceBar}${renderEmptyState({
      title: de ? "Keine Konfigurationseinträge gefunden" : "No Config Entries Found",
      subtitle: de
        ? `Richte ${domain} unter Einstellungen → Geräte & Dienste ein.`
        : `Configure ${domain} in Home Assistant Settings → Devices & Services.`,
      actionLabel: de ? "HA-Integrationen öffnen" : "Open HA Integrations",
      onAction: () => goHa(buildHaIntegrationUrl(domain)),
    })}`;
  }

  const active = entries.find((e) => e.entry_id === state.selectedEntryId) ?? entries[0];
  const haEntryUrl = buildHaIntegrationUrl(domain, active.entry_id);
  const flow = state.flow;
  const schema = flow?.data_schema ?? [];
  const staticStepDoc = flow?.step_id ? opts?.meta?.fieldDocs?.steps?.[flow.step_id] : undefined;
  const stepMeta = resolveFlowStepMeta(domain, flow?.step_id, state.liveTranslations, staticStepDoc);
  const stepTitle = stepMeta.title || (flow?.step_id ? prettifyFieldName(flow.step_id) : de ? "Optionen" : "Options");
  const entryStateLabel =
    active.state === "loaded"
      ? de ? "Geladen" : "Loaded"
      : active.state === "setup_retry"
        ? de ? "Wiederholen" : "Retrying"
        : active.state;
  const canGoBack = (state.stepHistory?.length ?? 0) > 1 && Boolean(opts?.onBackStep);
  const deepLinkUrl =
    typeof window !== "undefined"
      ? `${window.location.origin}${window.location.pathname}?tab=settings&config_entry=${encodeURIComponent(active.entry_id)}`
      : `?tab=settings&config_entry=${encodeURIComponent(active.entry_id)}`;

  return html`
    <div class="ha-tab-enter">
      ${appearanceBar}
      ${renderHeroCard({
        eyebrow: de ? `Integrationseinstellungen • ${domain}` : `Integration Settings • ${domain}`,
        value: active.title || domain,
        subtitle: `${de ? "Status" : "Entry state"}: ${entryStateLabel}${flow?.step_id ? ` • ${de ? "Schritt" : "Step"}: ${stepTitle}` : ""}`,
        badge: renderStatusPill(entryStateLabel, active.state === "loaded" ? "pos" : "warn"),
        actions: html`
          ${opts?.onReloadEntry
            ? html`
                <button
                  type="button"
                  class="ha-ui-btn"
                  ?disabled=${state.reloadingEntry}
                  @click=${() => opts.onReloadEntry?.(active.entry_id)}
                >
                  ${state.reloadingEntry ? (de ? "Lädt neu…" : "Reloading…") : (de ? "Neu laden" : "Reload Entry")}
                </button>
              `
            : nothing}
          ${opts?.onCopyDeepLink
            ? html`
                <button
                  type="button"
                  class="ha-ui-btn"
                  title=${de ? "Direktlink zu diesen Einstellungen kopieren" : "Copy direct link to these settings"}
                  @click=${() => opts.onCopyDeepLink?.(deepLinkUrl)}
                >
                  ${de ? "Link" : "Copy Link"}
                </button>
              `
            : nothing}
          ${!opts?.standalone
            ? html`
                <a
                  class="ha-ui-btn"
                  href=${haEntryUrl}
                  target="_top"
                  @click=${(e: Event) => {
                    if (opts?.onNavigateHa) {
                      e.preventDefault();
                      goHa(haEntryUrl);
                    }
                  }}
                >
                  ${de ? "HA-Einstellungen ↗" : "HA Settings ↗"}
                </a>
              `
            : nothing}
        `,
      })}

      ${entries.length > 1
        ? html`
            <div class="ha-glass-card">
              <label class="ha-cfg-label" for="ha-cfg-entry">${de ? "Konfigurationseintrag" : "Config Entry"}</label>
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
              title: de ? "Einstellungen gespeichert" : "Settings Saved",
              subtitle: de
                ? "Deine Konfigurationsänderungen wurden übernommen."
                : "Your configuration changes have been applied.",
              actionLabel: de ? "Optionen erneut öffnen" : "Re-open Options",
              onAction: () => onReload(active.entry_id),
            })
          : flow?.type === "show_progress"
            ? renderEmptyState({
                title: de ? "Vorgang läuft…" : "Operation In Progress",
                subtitle: flow.progress_action
                  ? `${de ? "Schritt" : "Step"}: ${prettifyFieldName(flow.progress_action)}`
                  : de
                    ? "Home Assistant wendet diese Einstellung gerade an…"
                    : "Home Assistant is applying this configuration step…",
                actionLabel: de ? "Fortschritt prüfen" : "Check Progress",
                onAction: () => onReload(active.entry_id),
              })
            : flow?.type === "abort"
              ? renderEmptyState({
                  title: de ? "Dialog abgebrochen" : "Options Flow Aborted",
                  subtitle: resolveFlowAbortReason(domain, flow.reason, state.liveTranslations, locale),
                  actionLabel: de ? "Neu starten" : "Restart Flow",
                  onAction: () => onReload(active.entry_id),
                })
              : flow?.type === "menu" && flow.menu_options
                ? renderMenuStep(domain, flow, state, stepTitle, stepMeta.description, locale, opts)
                : !schema.length
                  ? renderEmptyState({
                      title: de ? "Keine Inline-Optionen verfügbar" : "No Inline Options Available",
                      subtitle: de
                        ? "Diese Integration nutzt entitätsbasierte oder Zero-Config-Einstellungen."
                        : "This integration uses entity-based or zero-config settings.",
                      actionLabel: de ? "In HA-Einstellungen öffnen" : "Open in HA Settings",
                      onAction: () => goHa(haEntryUrl),
                    })
                  : html`
                      <div class="ha-cfg-step-head">
                        <div>
                          <strong style="font-size:0.96rem">${stepTitle}</strong>
                          ${stepMeta.description
                            ? html`<div style="font-size:0.8rem;color:var(--muted);margin-top:2px">${stepMeta.description}</div>`
                            : nothing}
                        </div>
                        <div class="ha-cfg-step-badges">
                          ${state.dirty
                            ? renderStatusPill(de ? "Ungespeichert" : "Unsaved", "warn")
                            : nothing}
                          ${(state.stepHistory?.length ?? 0) > 1
                            ? renderStatusPill(`${de ? "Schritt" : "Step"} ${state.stepHistory?.length}`, "accent")
                            : nothing}
                        </div>
                      </div>
                      ${flow?.errors?.base
                        ? html`<div class="ha-cfg-err-banner" role="alert">${resolveFlowError(domain, flow.errors.base, state.liveTranslations, locale)}</div>`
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
                      ${state.error ? html`<div class="ha-cfg-err-banner" role="alert">${state.error}</div>` : nothing}
                      ${state.savedMsg ? html`<div class="ha-cfg-saved-banner">${state.savedMsg}</div>` : nothing}
                      <div class="ha-cfg-actions">
                        ${canGoBack
                          ? html`
                              <button type="button" class="ha-ui-btn" ?disabled=${state.saving} @click=${opts!.onBackStep}>
                                ← ${de ? "Zurück" : "Back"}
                              </button>
                            `
                          : nothing}
                        <div class="ha-cfg-actions-right">
                          <button type="button" class="ha-ui-btn" ?disabled=${state.saving} @click=${() => onReload(active.entry_id)}>
                            ${de ? "Zurücksetzen" : "Reset"}
                          </button>
                          <button type="button" class="ha-ui-btn primary" ?disabled=${state.saving} @click=${onSubmit}>
                            ${state.saving
                              ? (de ? "Speichert…" : "Applying…")
                              : (de ? "Speichern & weiter" : "Save & Continue")}
                          </button>
                        </div>
                      </div>
                    `}
      </div>
    </div>
  `;
}
