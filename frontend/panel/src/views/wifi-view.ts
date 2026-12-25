import { html, nothing, type TemplateResult } from "lit";
import { fmtNumber, renderEmptyState, renderStatusPill } from "@faserf/ha-ui";
import type { PanelStrings } from "../i18n";
import type { WifiNode } from "../types";

export function renderOpenWrtWifi(
  radios: ReadonlyArray<WifiNode>,
  entryId: string,
  t: PanelStrings,
): TemplateResult {
  const filtered = entryId ? radios.filter((w) => w.entry_id === entryId) : radios;

  if (!filtered.length) {
    return renderEmptyState({ title: t.noWifi, subtitle: t.noWifiSub });
  }

  return html`
    <div class="ha-tab-enter ow-grid-wifi">
      ${filtered.map((w) => {
        const isUp = w.up && w.enabled && w.radio_enabled;
        return html`
          <div class="ow-card ow-card-col">
            <div class="ow-row-top">
              <div class="ow-min-w">
                <strong class="ow-title-lg">${w.ssid || w.name}</strong>
                <div class="ow-sub-xs">${[w.band, w.standard, w.radio || w.name].filter(Boolean).join(" · ")}</div>
              </div>
              ${renderStatusPill(isUp ? t.enabled : t.disabled, isUp ? "pos" : "neg")}
            </div>

            <div class="ow-wifi-stats">
              <div>
                <div class="ha-hero-eyebrow">${t.channel}</div>
                <div class="ow-wifi-val">${w.channel ?? "—"}${w.width ? ` (${w.width})` : ""}</div>
              </div>
              <div>
                <div class="ha-hero-eyebrow">${t.clients}</div>
                <div class="ow-wifi-val">${w.clients_count !== null ? fmtNumber(w.clients_count) : "—"}</div>
              </div>
              <div>
                <div class="ha-hero-eyebrow">${t.encryption}</div>
                <div class="ow-wifi-val">${w.encryption || "—"}</div>
              </div>
              <div>
                <div class="ha-hero-eyebrow">${t.txPower}</div>
                <div class="ow-wifi-val">${w.txpower !== null ? `${w.txpower} dBm` : "—"}</div>
              </div>
            </div>

            ${w.htmode ? html`<div class="ow-sub-xs">${w.htmode}</div>` : nothing}
          </div>
        `;
      })}
    </div>
  `;
}
