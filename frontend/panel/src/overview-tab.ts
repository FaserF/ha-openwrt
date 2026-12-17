import { LitElement, css, html } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import type { XraySnapshot } from "../../shared/types";
import { panelStyles } from "./styles";

/** The original X-Ray view: router cards and the client table. Fires `refresh` for the shell to reload. */
@customElement("openwrt-overview-tab")
export class OpenWrtOverviewTab extends LitElement {
  @property({ attribute: false }) public snap?: XraySnapshot;
  @state() private _filter = "";

  static styles = [panelStyles, css`
    .routers { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 12px; margin-bottom: 18px; }
    .card { transition: transform var(--ha-ui-spring-fast), border-color 160ms ease; }
    .card:hover { border-color: color-mix(in srgb, var(--primary-color, #03a9f4) 40%, var(--ha-ui-glass-border)); }
  `];

  protected render() {
    const q = this._filter.trim().toLowerCase();
    const clients = (this.snap?.clients ?? []).filter(
      (c) => !q || c.hostname.toLowerCase().includes(q) || c.ip.includes(q) || c.mac.toLowerCase().includes(q) || c.ssid.toLowerCase().includes(q)
    );
    return html`
      <div class="toolbar">
        <label class="grow">Filter clients
          <input type="search" placeholder="Filter host, IP, MAC, SSID..." .value=${this._filter} @input=${(e: Event) => (this._filter = (e.target as HTMLInputElement).value)} />
        </label>
        <button type="button" @click=${() => this.dispatchEvent(new Event("refresh"))}>Refresh</button>
      </div>
      <div class="routers">
        ${(this.snap?.routers ?? []).map((r) => html`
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
    `;
  }
}
