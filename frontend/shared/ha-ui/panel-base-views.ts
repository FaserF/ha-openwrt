import { html, nothing, type TemplateResult } from "lit";
import type { HaRepoMeta } from "../vite-repo-meta";
import { navigateToHaPath } from "../ha-panel-shell";
import { fetchOpenGitHubIssues, renderAboutView, type AboutViewState } from "./about-view";
import {
  isFlowDirty,
  loadIntegrationOptionsFlow,
  reloadIntegrationConfigEntry,
  renderConfigView,
  submitIntegrationOptionsFlow,
  type ConfigHassApi,
  type ConfigViewState,
} from "./config-view";
import { loadIntegrationOverviewData, type AutoOverviewState, type OverviewHassApi } from "./overview-view";
import { applyOptionsFlowNextStep } from "./panel-base-helpers";

export type HaPrimaryTab = "overview" | "custom";
export type HaSystemSubTab = "config" | "about";

/** Optional domain-specific primary tab declared by a HaPanelBase subclass. */
export interface HaPanelTabDef<T extends string = string> {
  id: T;
  label: string;
  icon: TemplateResult;
  badge?: number | string;
  render: () => TemplateResult | typeof nothing;
}

export async function runLoadOverview(hass: OverviewHassApi, domain: string, cur: AutoOverviewState): Promise<AutoOverviewState> {
  try {
    return { ...cur, ...(await loadIntegrationOverviewData(hass, domain)) };
  } catch (err) {
    return { ...cur, loading: false, error: err instanceof Error ? err.message : String(err) };
  }
}

export async function runLoadConfig(hass: ConfigHassApi, domain: string, cur: ConfigViewState, entryId?: string): Promise<ConfigViewState> {
  try {
    return { ...cur, ...(await loadIntegrationOptionsFlow(hass, domain, entryId, { entries: cur.entries, liveTranslations: cur.liveTranslations })) };
  } catch (err) {
    return { ...cur, loading: false, error: err instanceof Error ? err.message : String(err) };
  }
}

export async function runSaveConfig(hass: ConfigHassApi, cur: ConfigViewState, isGerman: boolean, overrideValues?: Record<string, unknown>): Promise<ConfigViewState> {
  const flowId = cur.flow?.flow_id;
  if (!flowId) return cur;
  try {
    const next = await submitIntegrationOptionsFlow(hass, flowId, overrideValues ?? cur.values, overrideValues ? undefined : cur.flow?.data_schema);
    return applyOptionsFlowNextStep(cur, next, isGerman);
  } catch (err) {
    return { ...cur, saving: false, error: err instanceof Error ? err.message : String(err) };
  }
}

export async function runLoadIssues(repo: string, cur: AboutViewState, hass?: ConfigHassApi & OverviewHassApi): Promise<AboutViewState> {
  try {
    return { ...cur, issues: await fetchOpenGitHubIssues(repo, false, hass), issuesLoading: false };
  } catch (err) {
    return { ...cur, issuesLoading: false, issuesError: err instanceof Error ? err.message : String(err) };
  }
}

export { reloadIntegrationConfigEntry };

export interface PanelSystemViewHost {
  hostEl: HTMLElement;
  meta: HaRepoMeta;
  hass?: ConfigHassApi;
  isGerman: boolean;
  standalone: boolean;
  sysTab: HaSystemSubTab;
  cfg: ConfigViewState;
  about: AboutViewState;
  onOpenSystem: (sub: HaSystemSubTab) => void;
  onCfgChange: (next: ConfigViewState) => void;
  onSaveConfig: (overrideValues?: Record<string, unknown>) => void;
  onLoadConfig: (entryId?: string) => void;
  onBackConfigStep: () => void;
  onReloadEntry: (entryId: string) => void;
  onAboutPatch: (patch: Partial<AboutViewState>) => void;
  onLoadIssues: () => void;
  onCopyText: (text: string) => void;
}

/** Shared System (Settings + About/README) subtab view renderer for HaPanelBase. */
export function renderPanelSystemView(ctx: PanelSystemViewHost): TemplateResult {
  const { meta, cfg, about, isGerman, sysTab } = ctx;
  return html`
    <div class="ha-subtabs">
      <button
        class="ha-subtab ${sysTab === "config" ? "active" : ""}"
        @click=${() => ctx.onOpenSystem("config")}
      >
        ${isGerman ? "Einstellungen" : "Settings"}
      </button>
      <button
        class="ha-subtab ${sysTab === "about" ? "active" : ""}"
        @click=${() => ctx.onOpenSystem("about")}
      >
        ${isGerman ? "Über & README" : "About & README"}
      </button>
    </div>
    ${sysTab === "config"
      ? renderConfigView(
          meta.domain,
          cfg,
          (k, v) => {
            const nextValues = { ...cfg.values, [k]: v };
            ctx.onCfgChange({
              ...cfg,
              values: nextValues,
              dirty: isFlowDirty(cfg.initialValues, nextValues),
            });
          },
          () => ctx.onSaveConfig(),
          (eid) => ctx.onLoadConfig(eid),
          ctx.hostEl,
          {
            meta,
            hass: ctx.hass,
            locale: isGerman ? "de" : "en",
            standalone: ctx.standalone,
            onToggleInfo: (key) => {
              ctx.onCfgChange({
                ...cfg,
                openInfoKeys: { ...cfg.openInfoKeys, [key]: !cfg.openInfoKeys?.[key] },
              });
            },
            onToggleSecret: (key) => {
              ctx.onCfgChange({
                ...cfg,
                revealedSecrets: { ...cfg.revealedSecrets, [key]: !cfg.revealedSecrets?.[key] },
              });
            },
            onSelectMenu: (nextStepId) => ctx.onSaveConfig({ next_step_id: nextStepId }),
            onBackStep: () => ctx.onBackConfigStep(),
            onOpenReadme: (sectionId) => {
              ctx.onAboutPatch({ subTab: "readme", readmeSectionId: sectionId });
              ctx.onOpenSystem("about");
            },
            onReloadEntry: (eid) => ctx.onReloadEntry(eid),
            onNavigateHa: (path) => navigateToHaPath(path),
            onCopyDeepLink: (url) => ctx.onCopyText(url),
          },
        )
      : renderAboutView(
          meta,
          about,
          (patch) => {
            ctx.onAboutPatch(patch);
            if (patch.subTab === "issues" && !about.issues && !about.issuesLoading) {
              ctx.onLoadIssues();
            }
          },
          () => ctx.onLoadIssues(),
          {
            locale: isGerman ? "de" : "en",
            standalone: ctx.standalone,
            onNavigateHa: (path) => navigateToHaPath(path),
            onCopyText: (text) => ctx.onCopyText(text),
            onOpenSettings: () => ctx.onOpenSystem("config"),
          },
        )}
  `;
}
