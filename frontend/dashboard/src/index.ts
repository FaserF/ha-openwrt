import { LitElement, css, html } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import type { HassLike } from "../../shared/types";

@customElement("openwrt-router-card")
export class OpenWrtRouterCard extends LitElement {
  @property({ attribute: false }) public hass?: HassLike;
  @state() private _config: Record<string, unknown> = {};

  static styles = css`
    ha-card { padding: 16px; display: block; }
    .hdr { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
    .title { font-weight: 600; font-size: 1.05rem; }
    .grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
    .box { background: var(--secondary-background-color); padding: 8px; border-radius: 8px; text-align: center; }
    .val { font-weight: 700; color: var(--primary-color); font-size: 1.1rem; }
    .lbl { font-size: 0.75rem; color: var(--secondary-text-color); }
    a { color: var(--primary-color); text-decoration: none; font-size: 0.85rem; }
  `;

  public setConfig(config: Record<string, unknown>): void {
    this._config = config ?? {};
  }

  private _val(suffixes: string[], fallback = "—"): string {
    const states = this.hass?.states ?? {};
    const k = Object.keys(states).find(
      (id) => id.startsWith("sensor.") && suffixes.some((s) => id.endsWith(s))
    );
    return k ? states[k].state : fallback;
  }

  protected render() {
    return html`
      <ha-card>
        <div class="hdr">
          <span class="title">${(this._config.title as string) || "OpenWrt Network"}</span>
          <a href="/openwrt-xray">X-Ray</a>
        </div>
        <div class="grid">
          <div class="box"><div class="val">${this._val(["_connected_devices", "_clients"], "0")}</div><div class="lbl">Clients</div></div>
          <div class="box"><div class="val">${this._val(["_cpu_usage", "_cpu_load"], "0%")}</div><div class="lbl">CPU</div></div>
          <div class="box"><div class="val">${this._val(["_memory_used_percent", "_memory_usage"], "0%")}</div><div class="lbl">RAM</div></div>
        </div>
      </ha-card>
    `;
  }
}

@customElement("openwrt-device-actions")
export class OpenWrtDeviceActions extends LitElement {
  @property({ attribute: false }) public hass?: HassLike;
  @property({ attribute: false }) public stateObj?: { entity_id: string; attributes?: Record<string, unknown> };
  @state() private _config: Record<string, unknown> = {};

  static styles = css`
    .row { display: flex; gap: 6px; padding-top: 6px; }
    button { flex: 1; border: 1px solid var(--divider-color); border-radius: 8px; padding: 6px; background: var(--secondary-background-color); color: var(--primary-text-color); cursor: pointer; font: inherit; font-size: 0.8rem; }
  `;

  public setConfig(config: Record<string, unknown>): void {
    this._config = config ?? {};
  }

  private async _wol(): Promise<void> {
    if (!this.hass?.callService || !this.stateObj) return;
    const data: Record<string, unknown> = { entity_id: this.stateObj.entity_id };
    if (this._config.entry_id) data.entry_id = this._config.entry_id;
    await this.hass.callService("openwrt", "wake_on_lan", data);
  }

  protected render() {
    return html`<div class="row"><button @click=${this._wol}>Wake on LAN</button></div>`;
  }
}

class OpenWrtNetworkSectionStrategy extends HTMLElement {
  static async generate(_config: Record<string, unknown>, hass: HassLike) {
    const entities = Object.keys(hass?.states ?? {})
      .filter((id) => id.startsWith("sensor.") && (id.includes("openwrt") || id.endsWith("_connected_devices")))
      .slice(0, 6);
    return {
      type: "grid",
      cards: [
        { type: "custom:openwrt-router-card", title: "OpenWrt Overview" },
        ...entities.map((entity) => ({ type: "tile", entity }))
      ]
    };
  }
}

if (typeof window !== "undefined") {
  if (!customElements.get("ll-strategy-section-openwrt-network-strategy")) {
    customElements.define("ll-strategy-section-openwrt-network-strategy", OpenWrtNetworkSectionStrategy);
  }
  const w = window as unknown as { customCards?: unknown[]; customStrategies?: unknown[] };
  w.customCards ??= [];
  w.customCards.push({ type: "openwrt-router-card", name: "OpenWrt Network Card", description: "Compact OpenWrt router metrics & X-Ray link" });
  if (!Array.isArray(w.customStrategies)) w.customStrategies = [];
  w.customStrategies.push({
    type: "openwrt-network-strategy",
    strategyType: "section",
    name: "OpenWrt Network"
  });
}
