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
    <div class="ha-tab-enter ow-home-stack">
      <div class="ha-ov-kpi-row">
        <div class="ha-ov-kpi">
          <div class="ha-hero-eyebrow">${t.routersOnline}</div>
          <div class="ha-ov-kpi-val">${onlineCount} / ${routers.length}</div>
        </div>
        <button
          type="button"
          class="ha-ov-kpi ow-kpi-btn"
          @click=${() => onJumpTab("clients")}
        >
          <div class="ha-hero-eyebrow">${t.connectedClients}</div>
          <div class="ha-ov-kpi-val">${fmtNumber(clients.length)}</div>
        </button>
        <div class="ha-ov-kpi ow-kpi-flex">
          <div>
            <div class="ha-hero-eyebrow">Status</div>
            <div class="ow-kpi-pill">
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

      <div class="ow-grid-routers">
        ${routers.map((r) => {
          const cpu = r.cpu_load;
          const mem = r.mem_pct;
          const cpuTone = cpu === null ? "neutral" : cpu >= 85 ? "neg" : cpu >= 65 ? "warn" : "pos";
          const memTone = mem === null ? "neutral" : mem >= 85 ? "neg" : mem >= 70 ? "warn" : "pos";
          const subtitle = [r.model || "OpenWrt", r.firmware].filter(Boolean).join(" · ");
          const missingMetrics = cpu === null && mem === null;
          const routerIfaces = interfaces.filter((i) => i.entry_id === r.entry_id && (i.name === "wan" || i.name === "lan" || i.ipv4));

          return html`
            <div class="ha-card ow-card">
              <div class="ow-row-top-gap">
                <div class="ow-min-w">
                  <strong class="ow-title-lg">${r.host}</strong>
                  <div class="ow-sub">${subtitle}</div>
                </div>
                ${renderStatusPill(r.online ? t.online : t.offline, r.online ? "pos" : "neg")}
              </div>

              <div class="ow-metrics-row">
                ${cpu !== null
                  ? renderProgressRing(cpu, t.cpu, cpuTone, 64)
                  : html`<div class="ow-metric-cell">
                      <div class="ha-hero-eyebrow">${t.cpu}</div>
                      <div class="ow-metric-na">—</div>
                    </div>`}
                ${mem !== null
                  ? renderProgressRing(mem, t.ram, memTone, 64)
                  : html`<div class="ow-metric-cell">
                      <div class="ha-hero-eyebrow">${t.ram}</div>
                      <div class="ow-metric-na">—</div>
                    </div>`}
                <div class="ow-metric-cell-wide">
                  <div class="ha-hero-eyebrow">${t.clients}</div>
                  <div class="ow-metric-num">${fmtNumber(r.client_count)}</div>
                  <div class="ow-sub-xxs">${r.uptime ? fmtDuration(r.uptime) : "—"}</div>
                </div>
              </div>

              <div class="ow-meta-row">
                ${r.mem_used != null && r.mem_total != null
                  ? html`<span>${t.ram}: ${fmtBytes(r.mem_used)} / ${fmtBytes(r.mem_total)}</span>`
                  : nothing}
                ${r.temperature != null ? html`<span>· ${t.temp}: ${r.temperature} °C</span>` : nothing}
                ${r.conntrack_count != null && r.conntrack_max != null
                  ? html`<span>· ${t.conntrack}: ${r.conntrack_count}/${r.conntrack_max}</span>`
                  : nothing}
              </div>

              ${missingMetrics
                ? html`<div class="ow-warn-block">${t.noDataHint}</div>`
                : nothing}

              ${routerIfaces.length
                ? html`<div class="ow-ifaces">
                    ${routerIfaces.slice(0, 4).map(
                      (i) => html`
                        <span class="ow-iface-item">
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
