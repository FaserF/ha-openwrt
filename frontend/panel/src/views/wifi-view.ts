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
    <div class="ha-tab-enter" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));gap:12px">
      ${filtered.map((w) => {
        const isUp = w.up && w.enabled && w.radio_enabled;
        return html`
          <div
            style="padding:14px;border-radius:var(--faserf-radius-lg,16px);background:var(--faserf-surface,var(--surface));border:1px solid var(--faserf-border,var(--border));box-shadow:var(--faserf-shadow-1);display:flex;flex-direction:column;gap:8px"
          >
            <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px">
              <div style="min-width:0">
                <strong style="font-size:1rem;word-break:break-word">${w.ssid || w.name}</strong>
                <div style="font-size:0.76rem;color:var(--faserf-text-muted,var(--muted));margin-top:2px">
                  ${[w.band, w.standard, w.radio || w.name].filter(Boolean).join(" · ")}
                </div>
              </div>
              ${renderStatusPill(isUp ? t.enabled : t.disabled, isUp ? "pos" : "neg")}
            </div>

            <div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;font-size:0.8rem;padding-top:6px;border-top:1px solid var(--faserf-border,var(--border))">
              <div>
                <div class="ha-hero-eyebrow">${t.channel}</div>
                <div style="font-weight:600;margin-top:2px">
                  ${w.channel ?? "—"}${w.width ? ` (${w.width})` : ""}
                </div>
              </div>
              <div>
                <div class="ha-hero-eyebrow">${t.clients}</div>
                <div style="font-weight:600;margin-top:2px">
                  ${w.clients_count !== null ? fmtNumber(w.clients_count) : "—"}
                </div>
              </div>
              <div>
                <div class="ha-hero-eyebrow">${t.encryption}</div>
                <div style="font-weight:600;margin-top:2px">${w.encryption || "—"}</div>
              </div>
              <div>
                <div class="ha-hero-eyebrow">${t.txPower}</div>
                <div style="font-weight:600;margin-top:2px">${w.txpower !== null ? `${w.txpower} dBm` : "—"}</div>
              </div>
            </div>

            ${w.htmode
              ? html`<div style="font-size:0.74rem;color:var(--faserf-text-muted,var(--muted))">${w.htmode}</div>`
              : nothing}
          </div>
        `;
      })}
    </div>
  `;
}
