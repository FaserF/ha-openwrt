import { html, nothing, type TemplateResult } from "lit";
import {
  fmtBytes,
  fmtDuration,
  fmtNumber,
  renderEmptyState,
  renderProgressRing,
  renderStatusPill,
} from "@faserf/ha-ui";
import type { PanelStrings } from "../i18n";
import type { XraySnapshot } from "../types";

export function renderOpenWrtHomeSlot(
  snap: XraySnapshot | undefined,
  busy: boolean,
  t: PanelStrings,
  onRefresh: () => void,
  onJumpTab: (tab: string) => void,
): TemplateResult {
  const routers = snap?.routers ?? [];
  const clients = snap?.clients ?? [];
  const interfaces = snap?.interfaces ?? [];
  const onlineCount = routers.filter((r) => r.online).length;

  if (snap && !routers.length) {
    return renderEmptyState({ title: t.noRouters, subtitle: t.noRoutersSub });
  }

  return html`
    <div class="ha-tab-enter" style="display:flex;flex-direction:column;gap:12px;margin-bottom:14px">
      <div class="ha-ov-kpi-row">
        <div class="ha-ov-kpi">
          <div class="ha-hero-eyebrow">${t.routersOnline}</div>
          <div class="ha-ov-kpi-val">${onlineCount} / ${routers.length}</div>
        </div>
        <button
          type="button"
          class="ha-ov-kpi"
          style="text-align:left;cursor:pointer;font:inherit;color:inherit"
          @click=${() => onJumpTab("clients")}
        >
          <div class="ha-hero-eyebrow">${t.connectedClients}</div>
          <div class="ha-ov-kpi-val">${fmtNumber(clients.length)}</div>
        </button>
        <div class="ha-ov-kpi" style="display:flex;align-items:center;justify-content:space-between;gap:8px">
          <div>
            <div class="ha-hero-eyebrow">Status</div>
            <div style="margin-top:4px">
              ${renderStatusPill(
                onlineCount === routers.length && routers.length > 0 ? t.allHealthy : t.degraded,
                onlineCount === routers.length && routers.length > 0 ? "pos" : "warn",
              )}
            </div>
          </div>
          <button class="ha-ui-btn primary" ?disabled=${busy} @click=${onRefresh}>
            ${busy ? t.refreshing : t.refresh}
          </button>
        </div>
      </div>

      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(290px,1fr));gap:12px">
        ${routers.map((r) => {
          const cpu = r.cpu_load;
          const mem = r.mem_pct;
          const cpuTone = cpu === null ? "neutral" : cpu >= 85 ? "neg" : cpu >= 65 ? "warn" : "pos";
          const memTone = mem === null ? "neutral" : mem >= 85 ? "neg" : mem >= 70 ? "warn" : "pos";
          const subtitle = [r.model || "OpenWrt", r.firmware].filter(Boolean).join(" · ");
          const missingMetrics = cpu === null && mem === null;
          const routerIfaces = interfaces.filter((i) => i.entry_id === r.entry_id && (i.name === "wan" || i.name === "lan" || i.ipv4));

          return html`
            <div
              class="ha-card"
              style="padding:14px;border-radius:var(--faserf-radius-lg,16px);background:var(--faserf-surface,var(--surface));border:1px solid var(--faserf-border,var(--border));box-shadow:var(--faserf-shadow-1)"
            >
              <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;margin-bottom:10px">
                <div style="min-width:0">
                  <strong style="font-size:1rem;word-break:break-word">${r.host}</strong>
                  <div style="font-size:0.78rem;color:var(--faserf-text-muted,var(--muted));margin-top:2px">
                    ${subtitle}
                  </div>
                </div>
                ${renderStatusPill(r.online ? t.online : t.offline, r.online ? "pos" : "neg")}
              </div>

              <div style="display:flex;justify-content:space-around;align-items:center;padding:8px 0;gap:8px;flex-wrap:wrap">
                ${cpu !== null
                  ? renderProgressRing(cpu, t.cpu, cpuTone, 64)
                  : html`<div style="text-align:center;min-width:64px">
                      <div class="ha-hero-eyebrow">${t.cpu}</div>
                      <div style="font-size:1.25rem;font-weight:800;margin-top:4px;color:var(--faserf-text-muted,var(--muted))">—</div>
                    </div>`}
                ${mem !== null
                  ? renderProgressRing(mem, t.ram, memTone, 64)
                  : html`<div style="text-align:center;min-width:64px">
                      <div class="ha-hero-eyebrow">${t.ram}</div>
                      <div style="font-size:1.25rem;font-weight:800;margin-top:4px;color:var(--faserf-text-muted,var(--muted))">—</div>
                    </div>`}
                <div style="text-align:center;min-width:72px">
                  <div class="ha-hero-eyebrow">${t.clients}</div>
                  <div style="font-size:1.35rem;font-weight:800;margin-top:2px">${fmtNumber(r.client_count)}</div>
                  <div style="font-size:0.72rem;color:var(--faserf-text-muted,var(--muted))">
                    ${r.uptime ? fmtDuration(r.uptime) : "—"}
                  </div>
                </div>
              </div>

              <div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:6px;font-size:0.74rem;color:var(--faserf-text-muted,var(--muted))">
                ${r.mem_used != null && r.mem_total != null
                  ? html`<span>${t.ram}: ${fmtBytes(r.mem_used)} / ${fmtBytes(r.mem_total)}</span>`
                  : nothing}
                ${r.temperature != null ? html`<span>· ${t.temp}: ${r.temperature} °C</span>` : nothing}
                ${r.conntrack_count != null && r.conntrack_max != null
                  ? html`<span>· ${t.conntrack}: ${r.conntrack_count}/${r.conntrack_max}</span>`
                  : nothing}
              </div>

              ${missingMetrics
                ? html`<div style="margin-top:8px;font-size:0.74rem;color:var(--faserf-warn,#d97706)">
                    ${t.noDataHint}
                  </div>`
                : nothing}

              ${routerIfaces.length
                ? html`<div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:10px;padding-top:8px;border-top:1px solid var(--faserf-border,var(--border))">
                    ${routerIfaces.slice(0, 4).map(
                      (i) => html`
                        <span style="font-size:0.74rem;display:inline-flex;align-items:center;gap:4px">
                          ${renderStatusPill(i.name.toUpperCase(), i.up ? "pos" : "neg")}
                          <code>${i.ipv4 || "—"}</code>
                        </span>
                      `,
                    )}
                  </div>`
                : nothing}
            </div>
          `;
        })}
      </div>
    </div>
  `;
}
