import { LitElement, css, html } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import type { HassLike, XraySnapshot } from "../../shared/types";

@customElement("openwrt-xray-panel")
export class OpenWrtXrayPanel extends LitElement {
  @property({ attribute: false }) public hass?: HassLike;
  @state() private _snap?: XraySnapshot;
  @state() private _filter = "";
  @state() private _error = "";

  static styles = css`
    :host { display: block; min-height: 100vh; background: var(--primary-background-color); color: var(--primary-text-color); font-family: var(--paper-font-body1_-_font-family, sans-serif); }
    .wrap { max-width: 1120px; margin: 0 auto; padding: 20px; }
    header { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 16px; }
    h1 { margin: 0; font-size: 1.4rem; }
    .routers { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 12px; margin-bottom: 18px; }
    .card { background: var(--card-background-color); border: 1px solid var(--divider-color); border-radius: 12px; padding: 14px; }
    .badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 0.75rem; font-weight: 600; background: var(--success-color, #16a34a); color: #fff; }
    .badge.off { background: var(--error-color, #dc2626); }
    input { padding: 7px 11px; border-radius: 8px; border: 1px solid var(--divider-color); background: var(--card-background-color); color: var(--primary-text-color); }
    button { border: 1px solid var(--divider-color); border-radius: 8px; padding: 7px 12px; cursor: pointer; background: var(--primary-color); color: var(--text-primary-color, #fff); }
    table { width: 100%; border-collapse: collapse; font-size: 0.88rem; }
    th, td { text-align: left; padding: 8px; border-bottom: 1px solid var(--divider-color); }
    .err { color: var(--error-color, #dc2626); margin-bottom: 12px; }
  `;

  protected updated(changed: Map<string, unknown>): void {
    if (changed.has("hass") && this.hass && !this._snap) void this._load();
  }

  private async _load(): Promise<void> {
    if (!this.hass) return;
    this._error = "";
    try {
      this._snap = await this.hass.callWS<XraySnapshot>({ type: "openwrt/xray_snapshot" });
    } catch (err) {
      this._error = err instanceof Error ? err.message : String(err);
    }
  }

  protected render() {
    const q = this._filter.trim().toLowerCase();
    const clients = (this._snap?.clients ?? []).filter(
      (c) => !q || c.hostname.toLowerCase().includes(q) || c.ip.includes(q) || c.mac.toLowerCase().includes(q) || c.ssid.toLowerCase().includes(q)
    );
    return html`
      <div class="wrap">
        <header>
          <h1>OpenWrt Network X-Ray</h1>
          <div style="display:flex;gap:8px;">
            <input placeholder="Filter host, IP, MAC, SSID..." .value=${this._filter} @input=${(e: Event) => (this._filter = (e.target as HTMLInputElement).value)} />
            <button @click=${this._load}>Refresh</button>
          </div>
        </header>
        ${this._error ? html`<div class="err">${this._error}</div>` : ""}
        <div class="routers">
          ${(this._snap?.routers ?? []).map((r) => html`
            <div class="card">
              <div style="display:flex;justify-content:space-between;align-items:center;">
                <strong>${r.host}</strong>
                <span class="badge ${r.online ? "" : "off"}">${r.online ? "Online" : "Offline"}</span>
              </div>
              <div style="font-size:0.82rem;color:var(--secondary-text-color);margin:6px 0;">${r.model} · ${r.firmware}</div>
              <div style="font-size:0.85rem;">Clients: <b>${r.client_count}</b> · CPU: <b>${r.cpu_load}%</b> · RAM: <b>${r.mem_pct}%</b></div>
            </div>
          `)}
        </div>
        <div class="card">
          <table>
            <thead><tr><th>Hostname</th><th>IP</th><th>MAC</th><th>SSID</th><th>Signal</th><th>Router</th></tr></thead>
            <tbody>
              ${clients.map((c) => html`<tr><td>${c.hostname || "—"}</td><td>${c.ip}</td><td>${c.mac}</td><td>${c.ssid || "Wired"}</td><td>${c.signal ?? "—"}</td><td>${c.router_host}</td></tr>`)}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }
}
