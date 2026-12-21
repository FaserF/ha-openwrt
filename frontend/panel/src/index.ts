import { LitElement, html, nothing, svg } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import repoMeta from "virtual:ha-repo-meta";
import {
  type AboutViewState,
  type AutoOverviewState,
  type ConfigHassApi,
  type ConfigViewState,
  type HaLogEntry,
  type HaNavItem,
  type LogLevel,
  type OverviewHassApi,
  extractFlowValues,
  fetchOpenGitHubIssues,
  haAboutStyles,
  haConfigStyles,
  haControlStyles,
  haLogViewerStyles,
  haOverviewStyles,
  haPanelShellStyles,
  haUiPrimitiveStyles,
  haUiTokens,
  isFlowDirty,
  loadIntegrationOptionsFlow,
  loadIntegrationOverviewData,
  navigateToHaPath,
  reloadIntegrationConfigEntry,
  renderAboutView,
  renderAutoOverview,
  renderConfigView,
  renderConnectionPulse,
  renderHaNav,
  renderHaTopBar,
  renderSkeletonCards,
  renderToast,
  resolveInitialPanelRoute,
  submitIntegrationOptionsFlow,
  syncPanelUrl,
} from "@faserf/ha-ui";
import { getStrings, resolvePanelLang } from "./i18n";
import type { XraySnapshot } from "./types";
import { renderOpenWrtClients } from "./views/clients-view";
import { renderOpenWrtHomeSlot } from "./views/home-view";
import { renderOpenWrtSystem, type SystemViewState } from "./views/system-view";
import { renderOpenWrtWifi } from "./views/wifi-view";
import "./dhcp-tab";
import "./dns-tab";

type TabId = "overview" | "clients" | "wifi" | "dhcp" | "dns" | "router_sys" | "system";

interface OpenWrtHass {
  locale?: { language?: string };
  states?: OverviewHassApi["states"];
  callWS<T = unknown>(msg: Record<string, unknown>): Promise<T>;
  callApi?<T = unknown>(method: string, path: string, data?: Record<string, unknown>): Promise<T>;
  callService?(
    domain: string,
    service: string,
    data?: Record<string, unknown>,
    target?: Record<string, unknown>,
    notifyOnError?: boolean,
    returnResponse?: boolean,
  ): Promise<unknown>;
}

@customElement("openwrt-xray-panel")
export class OpenWrtXrayPanel extends LitElement {
  static styles = [
    haUiTokens,
    haPanelShellStyles,
    haUiPrimitiveStyles,
    haControlStyles,
    haOverviewStyles,
    haAboutStyles,
    haConfigStyles,
    haLogViewerStyles,
  ];

  @property({ attribute: false }) public hass?: OpenWrtHass;
  @property({ attribute: false }) public route?: { path?: string; prefix?: string };
  @property({ type: Boolean }) public narrow = false;

  @state() private _tab: TabId = "overview";
  @state() private _sysTab: "config" | "about" = "config";
  @state() private _snap?: XraySnapshot;
  @state() private _filter = "";
  @state() private _band = "all";
  @state() private _busy = false;
  @state() private _err = "";
  @state() private _toast = "";
  @state() private _entryId = "";
  @state() private _overview: AutoOverviewState = {
    entities: [],
    devices: {},
    query: "",
    platformFilter: "all",
    expandedEntityIds: {},
  };
  @state() private _about: AboutViewState = {
    subTab: "overview",
    readmeSectionId: repoMeta.readmeSections[0]?.id ?? "overview",
  };
  @state() private _cfg: ConfigViewState = { values: {} };
  @state() private _preferredEntryId?: string;
  @state() private _sys: SystemViewState = {
    logs: [],
    logsLoading: false,
    logsError: "",
    logsFilter: "",
    logsLevel: "all",
    busyService: "",
  };

  connectedCallback(): void {
    super.connectedCallback();
    const initial = resolveInitialPanelRoute(repoMeta.panelConfig);
    if (initial.tab === "system") {
      this._tab = "system";
      this._sysTab = initial.sysTab;
      this._preferredEntryId = initial.entryId;
    }
  }

  willUpdate(changed: Map<string, unknown>): void {
    if (changed.has("hass") && this.hass) {
      if (this._tab === "system" && this._sysTab === "config" && !this._cfg.entries && !this._cfg.loading) {
        void this._loadConfig(this._preferredEntryId);
      }
      if (!this._snap && !this._busy) {
        void this._load();
      }
      if (!this._overview.entities.length && !this._overview.loading && !this._overview.error) {
        void this._loadOverview();
      }
    }
  }

  private async _load(): Promise<void> {
    if (!this.hass) return;
    this._busy = true;
    this._err = "";
    try {
      const snap = await this.hass.callWS<XraySnapshot>({ type: "openwrt/xray_snapshot" });
      this._snap = snap;
      if (!snap.routers.some((r) => r.entry_id === this._entryId)) {
        this._entryId = snap.routers[0]?.entry_id ?? "";
      }
    } catch (err) {
      this._err = err instanceof Error ? err.message : String(err);
    } finally {
      this._busy = false;
    }
  }

  private async _loadOverview(): Promise<void> {
    if (!this.hass) return;
    this._overview = { ...this._overview, loading: true, error: "" };
    try {
      const patch = await loadIntegrationOverviewData(this.hass as OverviewHassApi, repoMeta.domain);
      this._overview = { ...this._overview, ...patch };
    } catch (err) {
      this._overview = {
        ...this._overview,
        loading: false,
        error: err instanceof Error ? err.message : String(err),
      };
    }
  }

  private async _loadLogs(): Promise<void> {
    if (!this.hass?.callService || !this._entryId) return;
    this._sys = { ...this._sys, logsLoading: true, logsError: "" };
    try {
      const res = (await this.hass.callService(
        "openwrt",
        "get_system_logs",
        { config_entry_id: this._entryId, lines: 120 },
        undefined,
        false,
        true,
      )) as { response?: { logs?: string[] | string }; logs?: string[] | string } | undefined;
      const raw = res?.response?.logs ?? res?.logs ?? [];
      const lines = Array.isArray(raw) ? raw : String(raw).split(/\r?\n/).filter(Boolean);
      const entries: HaLogEntry[] = lines.map((line) => ({
        message: String(line),
        level: (/error|crit|emerg|fail/i.test(String(line))
          ? "error"
          : /warn/i.test(String(line))
            ? "warning"
            : "info") as LogLevel,
      }));
      this._sys = { ...this._sys, logs: entries, logsLoading: false };
    } catch (err) {
      this._sys = {
        ...this._sys,
        logsLoading: false,
        logsError: err instanceof Error ? err.message : String(err),
      };
    }
  }

  private async _manageService(name: string, action: "start" | "stop" | "restart"): Promise<void> {
    if (!this.hass?.callService || !this._entryId) return;
    this._sys = { ...this._sys, busyService: name };
    try {
      await this.hass.callService("openwrt", "manage_service", {
        config_entry_id: this._entryId,
        service: name,
        action,
      });
      this._toast = `${name}: ${action}`;
      await this._load();
    } catch (err) {
      this._err = err instanceof Error ? err.message : String(err);
    } finally {
      this._sys = { ...this._sys, busyService: "" };
    }
  }

  private async _rebootRouter(): Promise<void> {
    if (!this.hass?.callService || !this._entryId) return;
    try {
      await this.hass.callService("openwrt", "reboot", {
        config_entry_id: this._entryId,
      });
      this._toast = "Reboot command sent.";
    } catch (err) {
      this._err = err instanceof Error ? err.message : String(err);
    }
  }

  private _openSystem(sub: "config" | "about" = "config"): void {
    this._tab = "system";
    this._sysTab = sub;
    syncPanelUrl({
      tab: "system",
      sysTab: sub,
      entryId: sub === "config" ? this._cfg.selectedEntryId ?? this._preferredEntryId : undefined,
      aboutSubTab: this._about.subTab,
      readmeSectionId: this._about.readmeSectionId,
    });
    if (sub === "config" && this.hass && !this._cfg.entries && !this._cfg.loading) {
      void this._loadConfig(this._preferredEntryId);
    }
    if (sub === "about" && this._about.subTab === "issues" && !this._about.issues && !this._about.issuesLoading) {
      void this._loadIssues();
    }
  }

  private async _loadConfig(entryId?: string): Promise<void> {
    if (!this.hass) return;
    this._cfg = { ...this._cfg, loading: true, error: "", savedMsg: "" };
    try {
      const patch = await loadIntegrationOptionsFlow(this.hass as ConfigHassApi, repoMeta.domain, entryId);
      this._cfg = { ...this._cfg, ...patch };
    } catch (err) {
      this._cfg = { ...this._cfg, loading: false, error: err instanceof Error ? err.message : String(err) };
    }
  }

  private async _saveConfig(overrideValues?: Record<string, unknown>): Promise<void> {
    const flowId = this._cfg.flow?.flow_id;
    if (!this.hass || !flowId) return;
    this._cfg = { ...this._cfg, saving: true, error: "", savedMsg: "" };
    try {
      const next = await submitIntegrationOptionsFlow(
        this.hass as ConfigHassApi,
        flowId,
        overrideValues ?? this._cfg.values,
      );
      if (next.type === "form" || next.type === "menu") {
        const hist = [...(this._cfg.stepHistory ?? []), next.step_id || next.type];
        this._cfg = {
          ...this._cfg,
          saving: false,
          flow: next,
          stepHistory: hist,
          values: next.type === "form" ? extractFlowValues(next) : this._cfg.values,
        };
      } else {
        this._cfg = { ...this._cfg, saving: false, flow: next, savedMsg: "Options saved." };
      }
    } catch (err) {
      this._cfg = { ...this._cfg, saving: false, error: err instanceof Error ? err.message : String(err) };
    }
  }

  private async _reloadEntry(entryId: string): Promise<void> {
    if (!this.hass) return;
    this._cfg = { ...this._cfg, reloadingEntry: true, error: "" };
    try {
      await reloadIntegrationConfigEntry(this.hass as ConfigHassApi, entryId);
      await this._loadConfig(entryId);
      await this._load();
      await this._loadOverview();
    } catch (err) {
      this._cfg = { ...this._cfg, error: err instanceof Error ? err.message : String(err) };
    } finally {
      this._cfg = { ...this._cfg, reloadingEntry: false };
    }
  }

  private async _loadIssues(): Promise<void> {
    this._about = { ...this._about, issuesLoading: true, issuesError: "" };
    try {
      const issues = await fetchOpenGitHubIssues(repoMeta.githubRepo);
      this._about = { ...this._about, issues, issuesLoading: false };
    } catch (err) {
      this._about = {
        ...this._about,
        issuesLoading: false,
        issuesError: err instanceof Error ? err.message : String(err),
      };
    }
  }

  private _renderRouterPicker(t: ReturnType<typeof getStrings>) {
    const routers = this._snap?.routers ?? [];
    if (routers.length <= 1) return nothing;
    return html`
      <div style="margin-bottom:12px">
        <label style="display:inline-flex;align-items:center;gap:8px;font-size:0.86rem">
          ${t.router}
          <select
            style="min-height:40px;padding:4px 10px;border-radius:10px;border:1px solid var(--faserf-border,var(--border));background:var(--faserf-surface,var(--surface));color:inherit"
            .value=${this._entryId}
            @change=${(e: Event) => (this._entryId = (e.target as HTMLSelectElement).value)}
          >
            ${routers.map(
              (r) => html`<option value=${r.entry_id} ?selected=${r.entry_id === this._entryId}>
                ${r.host}${r.model ? ` (${r.model})` : ""}
              </option>`,
            )}
          </select>
        </label>
      </div>
    `;
  }

  protected render() {
    const t = getStrings(resolvePanelLang(this.hass));
    const routers = this._snap?.routers ?? [];
    const selectedRouter = routers.find((r) => r.entry_id === this._entryId) ?? routers[0];
    const anyOnline = routers.some((r) => r.online);

    const tabs: HaNavItem<Exclude<TabId, "system">>[] = [
      {
        id: "overview",
        label: t.overview,
        badge: routers.length || undefined,
        icon: svg`<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>`,
      },
      {
        id: "clients",
        label: t.clients,
        badge: this._snap?.clients?.length || undefined,
        icon: svg`<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="4" width="20" height="13" rx="2"/><path d="M8 21h8M12 17v4"/></svg>`,
      },
      {
        id: "wifi",
        label: t.wifi,
        badge: this._snap?.wireless?.length || undefined,
        icon: svg`<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 12.55a11 11 0 0 1 14.08 0M1.42 9a16 16 0 0 1 21.16 0M8.53 16.11a6 6 0 0 1 6.95 0M12 20h.01"/></svg>`,
      },
      {
        id: "dhcp",
        label: t.dhcp,
        icon: svg`<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="4" width="18" height="4" rx="1"/><rect x="3" y="10" width="18" height="4" rx="1"/><rect x="3" y="16" width="18" height="4" rx="1"/></svg>`,
      },
      {
        id: "dns",
        label: t.dns,
        icon: svg`<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><path d="M2 12h20M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/></svg>`,
      },
      {
        id: "router_sys",
        label: t.system,
        icon: svg`<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="3" width="20" height="8" rx="2"/><rect x="2" y="13" width="20" height="8" rx="2"/><path d="M6 7h.01M6 17h.01"/></svg>`,
      },
    ];

    const topIcon = svg`<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><path d="M1 9l2 2c4.97-4.97 13.03-4.97 18 0l2-2C16.93 2.93 7.08 2.93 1 9zm8 8l3 3 3-3c-1.65-1.66-4.34-1.66-6 0zm-4-4l2 2c2.76-2.76 7.24-2.76 10 0l2-2C15.14 9.14 8.87 9.14 5 13z"/></svg>`;
    const actions = html`
      ${this._snap ? renderConnectionPulse(anyOnline, anyOnline ? t.online : t.offline) : nothing}
      <button
        class="ha-icon-btn"
        ?disabled=${this._busy}
        title=${t.refresh}
        aria-label=${t.refresh}
        @click=${() => {
          void this._load();
          void this._loadOverview();
        }}
      >
        <svg class=${this._busy ? "ha-spin" : ""} width="20" height="20" viewBox="0 0 24 24" fill="currentColor">
          <path d="M17.65 6.35A7.958 7.958 0 0 0 12 4c-4.42 0-7.99 3.58-7.99 8s3.57 8 7.99 8c3.73 0 6.84-2.55 7.73-6h-2.08A5.99 5.99 0 0 1 12 18c-3.31 0-6-2.69-6-6s2.69-6 6-6c1.66 0 3.14.69 4.22 1.78L13 11h7V4l-2.35 2.35z"/>
        </svg>
      </button>
    `;

    return html`
      ${renderHaTopBar({
        host: this,
        title: "OpenWrt",
        icon: topIcon,
        actions,
        showBack: this._tab !== "overview",
        onBack: () => (this._tab = "overview"),
      })}
      <div class="ha-content">
        ${!this._snap && this._tab !== "system"
          ? renderSkeletonCards(3, 96)
          : this._tab === "overview"
            ? renderAutoOverview(
                this.hass as OverviewHassApi | undefined,
                repoMeta,
                this._overview,
                {
                  onStateChange: (patch) => (this._overview = { ...this._overview, ...patch }),
                  onReload: () => {
                    void this._load();
                    void this._loadOverview();
                  },
                  onNotify: (msg) => (this._toast = msg),
                  onOpenSettings: () => this._openSystem("config"),
                },
                {
                  beforeDevicesSlot: renderOpenWrtHomeSlot(
                    this._snap,
                    this._busy,
                    t,
                    () => {
                      void this._load();
                      void this._loadOverview();
                    },
                    (tab) => (this._tab = tab as TabId),
                  ),
                },
              )
            : this._tab === "clients"
              ? renderOpenWrtClients(
                  this._snap?.clients ?? [],
                  this._filter,
                  this._band,
                  t,
                  (q) => (this._filter = q),
                  (b) => (this._band = b),
                )
              : this._tab === "wifi"
                ? html`
                    ${this._renderRouterPicker(t)}
                    ${renderOpenWrtWifi(this._snap?.wireless ?? [], this._entryId, t)}
                  `
                : this._tab === "dhcp" || this._tab === "dns"
                  ? html`
                      ${this._renderRouterPicker(t)}
                      ${this._tab === "dhcp"
                        ? html`<openwrt-dhcp-tab .hass=${this.hass} .entryId=${this._entryId}></openwrt-dhcp-tab>`
                        : html`<openwrt-dns-tab .hass=${this.hass} .entryId=${this._entryId}></openwrt-dns-tab>`}
                    `
                  : this._tab === "router_sys"
                    ? html`
                        ${this._renderRouterPicker(t)}
                        ${renderOpenWrtSystem(
                          selectedRouter,
                          this._snap?.services ?? [],
                          this._sys,
                          t,
                          {
                            onLoadLogs: () => void this._loadLogs(),
                            onLogsFilter: (q) => (this._sys = { ...this._sys, logsFilter: q }),
                            onLogsLevel: (lvl) => (this._sys = { ...this._sys, logsLevel: lvl }),
                            onServiceAction: (name, action) => void this._manageService(name, action),
                            onReboot: () => void this._rebootRouter(),
                            onRequestConfirm: (confirm) => (this._sys = { ...this._sys, confirm }),
                          },
                        )}
                      `
                    : html`
                        <div class="ha-subtabs">
                          <button
                            class="ha-subtab ${this._sysTab === "config" ? "active" : ""}"
                            @click=${() => this._openSystem("config")}
                          >
                            ${t.settings}
                          </button>
                          <button
                            class="ha-subtab ${this._sysTab === "about" ? "active" : ""}"
                            @click=${() => this._openSystem("about")}
                          >
                            ${t.about}
                          </button>
                        </div>
                        ${this._sysTab === "config"
                          ? renderConfigView(
                              repoMeta.domain,
                              this._cfg,
                              (k, v) => {
                                const nextValues = { ...this._cfg.values, [k]: v };
                                this._cfg = {
                                  ...this._cfg,
                                  values: nextValues,
                                  dirty: isFlowDirty(this._cfg.initialValues, nextValues),
                                };
                              },
                              () => void this._saveConfig(),
                              (eid) => void this._loadConfig(eid),
                              this,
                              {
                                meta: repoMeta,
                                hass: this.hass as ConfigHassApi,
                                locale: resolvePanelLang(this.hass?.locale?.language) === "de" ? "de" : "en",
                                onToggleInfo: (key) =>
                                  (this._cfg = {
                                    ...this._cfg,
                                    openInfoKeys: { ...this._cfg.openInfoKeys, [key]: !this._cfg.openInfoKeys?.[key] },
                                  }),
                                onToggleSecret: (key) =>
                                  (this._cfg = {
                                    ...this._cfg,
                                    revealedSecrets: { ...this._cfg.revealedSecrets, [key]: !this._cfg.revealedSecrets?.[key] },
                                  }),
                                onSelectMenu: (nextStepId) => void this._saveConfig({ next_step_id: nextStepId }),
                                onBackStep: () => void this._loadConfig(this._cfg.selectedEntryId ?? this._preferredEntryId),
                                onOpenReadme: (sectionId) => {
                                  this._about = { ...this._about, subTab: "readme", readmeSectionId: sectionId };
                                  this._openSystem("about");
                                },
                                onReloadEntry: (eid) => void this._reloadEntry(eid),
                                onNavigateHa: (path) => navigateToHaPath(path),
                                onCopyDeepLink: (url) => {
                                  void navigator.clipboard?.writeText(url);
                                  this._toast = "Link copied.";
                                },
                              },
                            )
                          : renderAboutView(
                              repoMeta,
                              this._about,
                              (patch) => {
                                this._about = { ...this._about, ...patch };
                                syncPanelUrl({
                                  tab: "system",
                                  sysTab: "about",
                                  aboutSubTab: this._about.subTab,
                                  readmeSectionId: this._about.readmeSectionId,
                                });
                                if (patch.subTab === "issues" && !this._about.issues && !this._about.issuesLoading) {
                                  void this._loadIssues();
                                }
                              },
                              () => void this._loadIssues(),
                              {
                                locale: resolvePanelLang(this.hass?.locale?.language) === "de" ? "de" : "en",
                                onNavigateHa: (path) => navigateToHaPath(path),
                                onCopyText: (text) => {
                                  void navigator.clipboard?.writeText(text);
                                  this._toast = "Copied.";
                                },
                                onOpenSettings: () => this._openSystem("config"),
                              },
                            )}
                      `}
      </div>
      ${renderHaNav(
        tabs,
        this._tab === "system" ? "overview" : this._tab,
        (id) => (this._tab = id),
        "OpenWrt navigation",
        {
          active: this._tab === "system",
          label: `${t.settings} & ${t.about}`,
          onClick: () => this._openSystem(this._sysTab),
        },
      )}
      ${this._err ? renderToast(this._err, "err", undefined, undefined, () => (this._err = "")) : nothing}
      ${this._toast ? renderToast(this._toast, "info", undefined, undefined, () => (this._toast = "")) : nothing}
    `;
  }
}
