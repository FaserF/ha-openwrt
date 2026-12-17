import { LitElement, css, html, nothing } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { haUiTokens } from "../../shared/ha-ui/tokens.css";
import type { HassLike, XraySnapshot } from "../../shared/types";
import { errMsg } from "./actions";
import "./dhcp-tab";
import "./dns-tab";
import "./overview-tab";
import { panelStyles } from "./styles";

const TABS = [["overview", "Overview"], ["dhcp", "DHCP reservations"], ["dns", "DNS records"]] as const;
type Tab = (typeof TABS)[number][0];

@customElement("openwrt-xray-panel")
export class OpenWrtXrayPanel extends LitElement {
  @property({ attribute: false }) public hass?: HassLike;
  @state() private _snap?: XraySnapshot;
  @state() private _error = "";
  @state() private _tab: Tab = "overview";
  @state() private _entryId = "";

  static styles = [haUiTokens, panelStyles, css`
    :host { display: block; min-height: 100vh; background: var(--primary-background-color); color: var(--primary-text-color); font-family: var(--paper-font-body1_-_font-family, sans-serif); }
    .wrap { max-width: 1120px; margin: 0 auto; padding: 20px; animation: ha-tab-enter 240ms var(--ha-ui-spring) both; }
    header { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: end; gap: 12px; margin-bottom: 16px; }
    h1 { margin: 0; font-size: 1.4rem; letter-spacing: -0.015em; }
    [role="tablist"] { display: flex; gap: 4px; margin-bottom: 16px; border-bottom: 1px solid var(--ha-ui-glass-border); overflow-x: auto; }
    [role="tab"] { background: none; color: var(--secondary-text-color); border: 0; border-bottom: 2px solid transparent; border-radius: 0; white-space: nowrap; }
    [role="tab"]:focus-visible { outline-offset: -2px; } /* the tablist clips overflow */
    [role="tab"][aria-selected="true"] { color: var(--primary-text-color); border-bottom-color: var(--primary-color); }
  `];

  protected updated(changed: Map<string, unknown>): void {
    if (changed.has("hass") && this.hass && !this._snap) void this._load();
  }

  private async _load(): Promise<void> {
    if (!this.hass) return;
    this._error = "";
    try {
      const snap = await this.hass.callWS<XraySnapshot>({ type: "openwrt/xray_snapshot" });
      this._snap = snap;
      if (!snap.routers.some((r) => r.entry_id === this._entryId)) this._entryId = snap.routers[0]?.entry_id ?? "";
    } catch (err) {
      this._error = errMsg(err);
    }
  }

  private _onTabKey(e: KeyboardEvent): void {
    const i = TABS.findIndex(([id]) => id === this._tab);
    const next = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: TABS.length - 1 }[e.key];
    if (next === undefined) return;
    e.preventDefault();
    this._tab = TABS[(next + TABS.length) % TABS.length][0];
    void this.updateComplete.then(() => this.renderRoot.querySelector<HTMLElement>('[role="tab"][aria-selected="true"]')?.focus());
  }

  private _body() {
    if (this._tab === "overview") return html`<openwrt-overview-tab .snap=${this._snap} @refresh=${this._load}></openwrt-overview-tab>`;
    if (!this._entryId) return this._snap ? html`<div class="card">No OpenWrt router is configured.</div>` : nothing;
    return this._tab === "dhcp"
      ? html`<openwrt-dhcp-tab .hass=${this.hass} .entryId=${this._entryId}></openwrt-dhcp-tab>`
      : html`<openwrt-dns-tab .hass=${this.hass} .entryId=${this._entryId}></openwrt-dns-tab>`;
  }

  protected render() {
    const routers = this._snap?.routers ?? [];
    return html`
      <div class="wrap">
        <header>
          <h1>OpenWrt Network X-Ray</h1>
          ${this._tab !== "overview" && routers.length ? html`
            <label>Router
              <select @change=${(e: Event) => (this._entryId = (e.target as HTMLSelectElement).value)}>
                ${routers.map((r) => html`<option value=${r.entry_id} ?selected=${r.entry_id === this._entryId}>${r.host}${r.online ? "" : " (offline)"}</option>`)}
              </select>
            </label>` : nothing}
        </header>
        <div role="tablist" aria-label="Network X-Ray sections" @keydown=${this._onTabKey}>
          ${TABS.map(([id, text]) => html`<button type="button" role="tab" id="tab-${id}" aria-controls="tabpanel" aria-selected=${this._tab === id} tabindex=${this._tab === id ? 0 : -1} @click=${() => (this._tab = id)}>${text}</button>`)}
        </div>
        ${this._error ? html`<div class="err" role="alert">${this._error}</div>` : nothing}
        <div role="tabpanel" id="tabpanel" aria-labelledby="tab-${this._tab}">${this._body()}</div>
      </div>
    `;
  }
}
