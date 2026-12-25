import { LitElement, html, nothing, svg, type CSSResultGroup, type TemplateResult } from "lit";
import { property, state } from "lit/decorators.js";
import type { HaRepoMeta } from "../vite-repo-meta";
import { haPanelShellStyles, renderHaNav, renderHaTopBar, syncHostFaserfTheme, syncPanelUrl } from "../ha-panel-shell";
import { haAboutStyles, type AboutViewState } from "./about-view";
import { haConfigStyles, type ConfigHassApi, type ConfigViewState } from "./config-view";
import { haControlStyles, renderToast } from "./controls";
import { haOverviewStyles, renderAutoOverview, type AutoOverviewCallbacks, type AutoOverviewSlots, type AutoOverviewState, type OverviewHassApi } from "./overview-view";
import {
  buildPanelNavTabs,
  buildPanelUrlParams,
  createInitialAboutState,
  createInitialOverviewState,
  createInitialResilienceState,
  isGermanLocale,
  resolvePanelRouteUpdate,
} from "./panel-base-helpers";
import {
  reloadIntegrationConfigEntry,
  renderPanelSystemView,
  runLoadConfig,
  runLoadIssues,
  runLoadOverview,
  runSaveConfig,
  type HaPanelTabDef,
  type HaPrimaryTab,
  type HaSystemSubTab,
} from "./panel-base-views";
import { haUiPrimitiveStyles } from "./primitives";
import { HaPanelResilienceController, haResilienceStyles, type HaResilienceState } from "./resilience";
import { haUiTokens } from "./tokens.css";

export type { HaPanelTabDef, HaPrimaryTab, HaSystemSubTab };

/**
 * Reusable LitElement base class for FaserF Home Assistant integration panels.
 * Eliminates boilerplate across ha-* repos: subclasses only provide `repoMeta`
 * and override `renderHomeSection()` / `renderCustomSection()` as needed.
 */
export abstract class HaPanelBase extends LitElement {
  static baseStyles: CSSResultGroup[] = [
    haUiTokens,
    haPanelShellStyles,
    haUiPrimitiveStyles,
    haControlStyles,
    haOverviewStyles,
    haAboutStyles,
    haConfigStyles,
    haResilienceStyles,
  ];

  @property({ attribute: false }) public hass?: ConfigHassApi & OverviewHassApi;
  @property({ attribute: false }) public route?: { path?: string; prefix?: string };
  @property({ type: Boolean }) public narrow = false;
  @property({ type: Boolean }) public standalone = false;

  @state() protected _tab: string = "overview";
  @state() protected _sysTab: HaSystemSubTab = "config";
  @state() protected _preferredEntryId?: string;
  @state() protected _toast = "";
  @state() protected _overview: AutoOverviewState = createInitialOverviewState();
  @state() protected _about: AboutViewState = createInitialAboutState();
  @state() protected _cfg: ConfigViewState = { values: {} };
  @state() protected _resilienceState: HaResilienceState = createInitialResilienceState();

  private _toastTimer?: number;
  private _resilience?: HaPanelResilienceController;
  private _onLocationChanged = (): void => {
    this._applyRouteFromLocation(false);
  };

  protected abstract get repoMeta(): HaRepoMeta;
  protected renderHomeSection(): TemplateResult | typeof nothing { return nothing; }
  protected renderCustomSection(): TemplateResult | typeof nothing { return nothing; }
  protected getDomainTabs(): HaPanelTabDef[] { return []; }
  protected get topBarActions(): TemplateResult | typeof nothing { return nothing; }
  protected get isGerman(): boolean { return isGermanLocale(this.hass); }
  protected getOverviewSlots(): AutoOverviewSlots | undefined { return undefined; }

  protected get panelIcon(): TemplateResult {
    return svg`<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="18" height="18" rx="4"/><path d="M9 12h6M12 9v6"/></svg>`;
  }

  protected _applyRouteFromLocation(isInitial = false): void {
    const patch = resolvePanelRouteUpdate(this.repoMeta, this.route, this.getDomainTabs(), Boolean(this.hass), this._cfg, isInitial);
    if (!patch.shouldApply) return;
    this._tab = patch.tab;
    this._sysTab = patch.sysTab;
    this._preferredEntryId = patch.preferredEntryId;
    if (patch.aboutPatch) this._about = { ...this._about, ...patch.aboutPatch };
    if (patch.shouldLoadConfig) void this._loadConfig(patch.preferredEntryId);
  }

  connectedCallback(): void {
    super.connectedCallback();
    const meta = this.repoMeta;
    syncHostFaserfTheme(this);
    this._about = { ...this._about, readmeSectionId: meta.readmeSections[0]?.id ?? "overview" };
    this._applyRouteFromLocation(true);
    if (typeof window !== "undefined") {
      window.addEventListener("location-changed", this._onLocationChanged);
      window.addEventListener("popstate", this._onLocationChanged);
    }
    const syncPerf = (st: HaResilienceState) => {
      this._resilienceState = st;
      this.classList.toggle("faserf-low-perf", st.lowPerf);
    };
    this._resilience = new HaPanelResilienceController(meta.domain ?? "panel", syncPerf);
    this._resilience.start(syncPerf);
  }

  disconnectedCallback(): void {
    if (typeof window !== "undefined") {
      window.removeEventListener("location-changed", this._onLocationChanged);
      window.removeEventListener("popstate", this._onLocationChanged);
    }
    this._resilience?.stop();
    this._resilience = undefined;
    if (this._toastTimer !== undefined) {
      window.clearTimeout(this._toastTimer);
      this._toastTimer = undefined;
    }
    super.disconnectedCallback();
  }

  willUpdate(changed: Map<string, unknown>): void {
    if (changed.has("route") && changed.get("route") !== undefined) this._applyRouteFromLocation(false);
    if (changed.has("hass") && this.hass) {
      if (this._tab === "system" && this._sysTab === "config" && !this._cfg.entries && !this._cfg.loading) {
        void this._loadConfig(this._preferredEntryId);
      }
      if (!this._overview.entities.length && !this._overview.loading && !this._overview.error) {
        void this._loadOverview();
      }
    }
  }

  protected showToast(msg: string, durationMs = 2600): void {
    this._toast = msg;
    if (this._toastTimer !== undefined) window.clearTimeout(this._toastTimer);
    this._toastTimer = window.setTimeout(() => { this._toast = ""; this._toastTimer = undefined; }, durationMs);
  }

  protected async copyText(text: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(text);
      this.showToast(this.isGerman ? "In Zwischenablage kopiert." : "Copied to clipboard.");
    } catch {
      this.showToast(this.isGerman ? "Kopieren fehlgeschlagen." : "Copy failed.");
    }
  }

  protected _goBackConfigStep(): void {
    if ((this._cfg.stepHistory?.length ?? 0) <= 1) return;
    void this._loadConfig(this._cfg.selectedEntryId ?? this._preferredEntryId);
  }

  protected async _loadOverview(): Promise<void> {
    if (!this.hass) return;
    this._overview = { ...this._overview, loading: true, error: "" };
    this._overview = await runLoadOverview(this.hass, this.repoMeta.domain, this._overview);
  }

  protected _syncUrl(): void {
    syncPanelUrl(buildPanelUrlParams(this._tab, this._sysTab, this._cfg.selectedEntryId, this._preferredEntryId, this._about));
  }

  protected _openSystem(sub: HaSystemSubTab = "config", entryId?: string): void {
    this._tab = "system";
    this._sysTab = sub;
    if (entryId) this._preferredEntryId = entryId;
    this._syncUrl();
    if (sub === "config" && this.hass && (!this._cfg.entries || entryId) && !this._cfg.loading) {
      void this._loadConfig(entryId ?? this._preferredEntryId);
    }
    if (sub === "about" && this._about.subTab === "issues" && !this._about.issues && !this._about.issuesLoading) {
      void this._loadIssues();
    }
  }

  protected async _loadConfig(entryId?: string): Promise<void> {
    if (!this.hass) return;
    this._cfg = { ...this._cfg, loading: true, error: "", savedMsg: "" };
    this._cfg = await runLoadConfig(this.hass, this.repoMeta.domain, this._cfg, entryId);
    if (this._tab === "system" && this._sysTab === "config") this._syncUrl();
  }

  protected async _saveConfig(overrideValues?: Record<string, unknown>): Promise<void> {
    if (!this.hass || !this._cfg.flow?.flow_id) return;
    this._cfg = { ...this._cfg, saving: true, error: "", savedMsg: "" };
    this._cfg = await runSaveConfig(this.hass, this._cfg, this.isGerman, overrideValues);
  }

  protected async _reloadEntry(entryId: string): Promise<void> {
    if (!this.hass) return;
    this._cfg = { ...this._cfg, reloadingEntry: true, error: "" };
    try {
      await reloadIntegrationConfigEntry(this.hass, entryId);
      this.showToast("Integration entry reloaded.");
      await this._loadConfig(entryId);
      await this._loadOverview();
    } catch (err) {
      this._cfg = { ...this._cfg, error: err instanceof Error ? err.message : String(err) };
    } finally {
      this._cfg = { ...this._cfg, reloadingEntry: false };
    }
  }

  protected async _loadIssues(): Promise<void> {
    this._about = { ...this._about, issuesLoading: true, issuesError: "" };
    this._about = await runLoadIssues(this.repoMeta.githubRepo, this._about, this.hass);
  }

  protected getOverviewCallbacks(): AutoOverviewCallbacks {
    return {
      onStateChange: (patch) => { this._overview = { ...this._overview, ...patch }; },
      onReload: () => void this._loadOverview(),
      onNotify: (msg) => this.showToast(msg),
      onOpenSettings: () => this._openSystem("config"),
    };
  }

  render(): TemplateResult {
    const meta = this.repoMeta;
    const { tabs, overviewEnabled, customEnabled, defaultTab, activeDomainTab, activePrimary } =
      buildPanelNavTabs(meta, this.getDomainTabs(), this._tab, this._overview.entities.length, this.isGerman);
    const topBarActions = this.topBarActions;

    return html`
      ${renderHaTopBar({
        host: this,
        title: meta.name || meta.panelConfig?.title || meta.domain,
        icon: this.panelIcon,
        standalone: this.standalone,
        actions: topBarActions === nothing ? undefined : topBarActions,
        showBack: !this.standalone && this._tab !== defaultTab,
        onBack: () => { this._tab = defaultTab; this._syncUrl(); },
      })}
      <div class="ha-content">
        ${this._tab === "overview" && overviewEnabled
          ? html`${this.renderHomeSection()}${renderAutoOverview(this.hass, meta, this._overview, this.getOverviewCallbacks(), this.getOverviewSlots())}`
          : activeDomainTab
            ? html`${activeDomainTab.render()}`
            : this._tab === "custom" && customEnabled
              ? html`${this.renderCustomSection()}`
              : renderPanelSystemView({
                  hostEl: this, meta, hass: this.hass, isGerman: this.isGerman, standalone: this.standalone,
                  sysTab: this._sysTab, cfg: this._cfg, about: this._about,
                  onOpenSystem: (sub) => this._openSystem(sub),
                  onCfgChange: (next) => { this._cfg = next; },
                  onSaveConfig: (vals) => void this._saveConfig(vals),
                  onLoadConfig: (eid) => void this._loadConfig(eid),
                  onBackConfigStep: () => this._goBackConfigStep(),
                  onReloadEntry: (eid) => void this._reloadEntry(eid),
                  onAboutPatch: (patch) => { this._about = { ...this._about, ...patch }; this._syncUrl(); },
                  onLoadIssues: () => void this._loadIssues(),
                  onCopyText: (t) => void this.copyText(t),
                })}
      </div>
      ${this._toast ? renderToast(this._toast, "info", undefined, undefined, () => { this._toast = ""; }) : nothing}
      ${renderHaNav(tabs, activePrimary, (id) => { this._tab = id; this._syncUrl(); }, "Navigation", {
        active: this._tab === "system",
        label: this.isGerman ? "Einstellungen & Über" : "Settings & About",
        onClick: () => this._openSystem(this._sysTab),
      })}
    `;
  }
}
