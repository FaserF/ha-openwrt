import { LitElement, html, nothing, svg } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import repoMeta from "virtual:ha-repo-meta";
import {
  type AboutViewState,
  type ConfigHassApi,
  type ConfigViewState,
  type HaNavItem,
  extractFlowValues,
  fetchOpenGitHubIssues,
  haAboutStyles,
  haConfigStyles,
  haControlStyles,
  haPanelShellStyles,
  haUiPrimitiveStyles,
  haUiTokens,
  loadIntegrationOptionsFlow,
  reloadIntegrationConfigEntry,
  renderAboutView,
  renderConfigView,
  renderConnectionPulse,
  renderHaNav,
  renderHaTopBar,
  renderSkeletonCards,
  renderToast,
  resolveInitialPanelRoute,
  submitIntegrationOptionsFlow,
} from "@faserf/ha-ui";
import type { HassLike, XraySnapshot } from "../../shared/types";
import { renderOpenWrtClients } from "./clients-view";
import { renderOpenWrtOverview } from "./overview-view";
import "./dhcp-tab";
import "./dns-tab";

type TabId = "overview" | "clients" | "dhcp" | "dns" | "system";

@customElement("openwrt-xray-panel")
export class OpenWrtXrayPanel extends LitElement {
  static styles = [haUiTokens, haPanelShellStyles, haUiPrimitiveStyles, haControlStyles, haAboutStyles, haConfigStyles];

  @property({ attribute: false }) public hass?: HassLike & ConfigHassApi;
  @state() private _tab: TabId = "overview";
  @state() private _sysTab: "config" | "about" = "config";
  @state() private _snap?: XraySnapshot;
  @state() private _filter = "";
  @state() private _band = "all";
  @state() private _busy = false;
  @state() private _err = "";
  @state() private _about: AboutViewState = {
    subTab: "overview",
    readmeSectionId: repoMeta.readmeSections[0]?.id ?? "overview",
  };
  @state() private _cfg: ConfigViewState = { values: {} };
  @state() private _preferredEntryId?: string;
  @state() private _entryId = "";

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

  private _openSystem(sub: "config" | "about" = "config"): void {
    this._tab = "system";
    this._sysTab = sub;
    if (sub === "config" && this.hass && !this._cfg.entries && !this._cfg.loading) {
      void this._loadConfig();
    }
    if (sub === "about" && this._about.subTab === "issues" && !this._about.issues && !this._about.issuesLoading) {
      void this._loadIssues();
    }
  }

  private async _loadConfig(entryId?: string): Promise<void> {
    if (!this.hass) return;
    this._cfg = { ...this._cfg, loading: true, error: "", savedMsg: "" };
    try {
      const patch = await loadIntegrationOptionsFlow(this.hass, repoMeta.domain, entryId);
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
        this.hass,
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
      await reloadIntegrationConfigEntry(this.hass, entryId);
      await this._loadConfig(entryId);
      await this._load();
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
      this._about = { ...this._about, issuesLoading: false, issuesError: err instanceof Error ? err.message : String(err) };
    }
  }

  protected render() {
    const routers = this._snap?.routers ?? [];
    const anyOnline = routers.some((r) => r.online);
    const tabs: HaNavItem<"overview" | "clients" | "dhcp" | "dns">[] = [
      { id: "overview", label: "Overview", badge: routers.length || undefined, icon: svg`<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm-1 17.93c-3.95-.49-7-3.85-7-7.93 0-.62.08-1.21.21-1.79L9 15v1c0 1.1.9 2 2 2v1.93zm6.9-2.54c-.26-.81-1-1.39-1.9-1.39h-1v-3c0-.55-.45-1-1-1H8v-2h2c.55 0 1-.45 1-1V7h2c1.1 0 2-.9 2-2v-.41c2.93 1.19 5 4.06 5 7.41 0 2.08-.8 3.97-2.1 5.39z"/></svg>` },
      { id: "clients", label: "Clients", badge: this._snap?.clients?.length || undefined, icon: svg`<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><path d="M4 6h18V4H4c-1.1 0-2 .9-2 2v11H0v3h14v-3H4V6zm19 2h-6c-.55 0-1 .45-1 1v10c0 .55.45 1 1 1h6c.55 0 1-.45 1-1V9c0-.55-.45-1-1-1zm-1 9h-4v-7h4v7z"/></svg>` },
      { id: "dhcp", label: "DHCP", icon: svg`<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><path d="M4 4h16v4H4V4zm0 6h16v4H4v-4zm0 6h16v4H4v-4z"/></svg>` },
      { id: "dns", label: "DNS", icon: svg`<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><path d="M12 2a10 10 0 100 20 10 10 0 000-20zm7.93 9h-3.95a15.7 15.7 0 00-1.38-5.01A8.03 8.03 0 0119.93 11zM12 4.04c.83 1.2 1.48 2.53 1.91 3.96h-3.82c.43-1.43 1.08-2.76 1.91-3.96zM4.07 13h3.95c.14 1.75.6 3.44 1.38 5.01A8.03 8.03 0 014.07 13zm3.95-2H4.07a8.03 8.03 0 015.33-5.01A15.7 15.7 0 008.02 11zm3.98 8.96c-.83-1.2-1.48-2.53-1.91-3.96h3.82c-.43 1.43-1.08 2.76-1.91 3.96zM14.34 14H9.66c-.1-.66-.16-1.32-.16-2s.06-1.35.16-2h4.68c.09.65.16 1.32.16 2s-.07 1.34-.16 2zm.25 4.01c.78-1.57 1.24-3.26 1.38-5.01h3.95a8.03 8.03 0 01-5.33 5.01z"/></svg>` },
    ];
    const icon = svg`<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><path d="M1 9l2 2c4.97-4.97 13.03-4.97 18 0l2-2C16.93 2.93 7.08 2.93 1 9zm8 8l3 3 3-3c-1.65-1.66-4.34-1.66-6 0zm-4-4l2 2c2.76-2.76 7.24-2.76 10 0l2-2C15.14 9.14 8.87 9.14 5 13z"/></svg>`;
    const actions = html`
      ${this._snap ? renderConnectionPulse(anyOnline, anyOnline ? "Mesh Online" : "Offline") : nothing}
      <button class="ha-icon-btn" ?disabled=${this._busy} title="Refresh" aria-label="Refresh" @click=${() => this._load()}>
        <svg class=${this._busy ? "ha-spin" : ""} width="20" height="20" viewBox="0 0 24 24" fill="currentColor">
          <path d="M17.65 6.35A7.958 7.958 0 0 0 12 4c-4.42 0-7.99 3.58-7.99 8s3.57 8 7.99 8c3.73 0 6.84-2.55 7.73-6h-2.08A5.99 5.99 0 0 1 12 18c-3.31 0-6-2.69-6-6s2.69-6 6-6c1.66 0 3.14.69 4.22 1.78L13 11h7V4l-2.35 2.35z"/>
        </svg>
      </button>
    `;

    return html`
      ${renderHaTopBar({
        host: this,
        title: "OpenWrt Network X-Ray",
        icon,
        actions,
        showBack: this._tab !== "overview",
        onBack: () => (this._tab = "overview"),
      })}
      <div class="ha-content">
        ${!this._snap
          ? renderSkeletonCards(3, 96)
          : this._tab === "overview"
            ? renderOpenWrtOverview(this._snap, this._busy, () => void this._load())
            : this._tab === "clients"
              ? renderOpenWrtClients(
                  this._snap.clients ?? [],
                  this._filter,
                  this._band,
                  (q) => (this._filter = q),
                  (b) => (this._band = b),
                )
              : this._tab === "dhcp" || this._tab === "dns"
                ? html`
                    ${routers.length > 1
                      ? html`<div style="margin-bottom:12px;">
                          <label style="display:inline-flex;align-items:center;gap:8px;font-size:0.88rem;">
                            Router
                            <select .value=${this._entryId} @change=${(e: Event) => (this._entryId = (e.target as HTMLSelectElement).value)}>
                              ${routers.map((r) => html`<option value=${r.entry_id} ?selected=${r.entry_id === this._entryId}>${r.host}${r.model ? ` (${r.model})` : ""}</option>`)}
                            </select>
                          </label>
                        </div>`
                      : nothing}
                    ${this._tab === "dhcp"
                      ? html`<openwrt-dhcp-tab .hass=${this.hass} .entryId=${this._entryId}></openwrt-dhcp-tab>`
                      : html`<openwrt-dns-tab .hass=${this.hass} .entryId=${this._entryId}></openwrt-dns-tab>`}
                  `
                : html`
                  <div class="ha-subtabs">
                    <button class="ha-subtab ${this._sysTab === "config" ? "active" : ""}" @click=${() => this._openSystem("config")}>
                      Integration Config
                    </button>
                    <button class="ha-subtab ${this._sysTab === "about" ? "active" : ""}" @click=${() => this._openSystem("about")}>
                      About & README
                    </button>
                  </div>
                  ${this._sysTab === "config"
                    ? renderConfigView(
                        repoMeta.domain,
                        this._cfg,
                        (k, v) => (this._cfg = { ...this._cfg, values: { ...this._cfg.values, [k]: v } }),
                        () => void this._saveConfig(),
                        (eid) => void this._loadConfig(eid),
                        this,
                        {
                          meta: repoMeta,
                          hass: this.hass as any,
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
                          onOpenReadme: (sectionId) => {
                            this._about = { ...this._about, subTab: "readme", readmeSectionId: sectionId };
                            this._openSystem("about");
                          },
                          onReloadEntry: (eid) => void this._reloadEntry(eid),
                        },
                      )
                    : renderAboutView(
                        repoMeta,
                        this._about,
                        (patch) => {
                          this._about = { ...this._about, ...patch };
                          if (patch.subTab === "issues" && !this._about.issues && !this._about.issuesLoading) {
                            void this._loadIssues();
                          }
                        },
                        () => void this._loadIssues(),
                      )}
                `}
      </div>
      ${renderHaNav(tabs, this._tab === "system" ? "overview" : this._tab, (id) => (this._tab = id), "OpenWrt sections", {
        active: this._tab === "system",
        label: "Config & About",
        onClick: () => this._openSystem(this._sysTab),
      })}
      ${renderToast(this._err, "err", undefined, undefined, () => (this._err = ""))}
    `;
  }
}
