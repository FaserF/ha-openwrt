import { html, type TemplateResult } from "lit";
import {
  renderEmptyState,
  renderHeroCard,
  renderProgressRing,
  renderStatusPill,
} from "../../shared/ha-ui";
import type { XraySnapshot } from "../../shared/types";

function fmtUptime(secs: number): string {
  if (!secs) return "—";
  const d = Math.floor(secs / 86400);
  const h = Math.floor((secs % 86400) / 3600);
  return d > 0 ? `${d}d ${h}h` : `${h}h`;
}

export function renderOpenWrtOverview(
  snap: XraySnapshot,
  busy: boolean,
  onRefresh: () => void,
): TemplateResult {
  const routers = snap.routers ?? [];
  const onlineCount = routers.filter((r) => r.online).length;
  const totalClients = snap.clients?.length ?? 0;

  if (!routers.length) {
    return renderEmptyState({
      title: "No OpenWrt Routers Found",
      subtitle: "Configure an OpenWrt router in Home Assistant Settings -> Devices & Services.",
    });
  }

  return html`
    <div class="ha-tab-enter">
      ${renderHeroCard({
        eyebrow: "OpenWrt Mesh & Network X-Ray",
        value: `${onlineCount} / ${routers.length} Online`,
        subtitle: `${totalClients} connected clients across all access points`,
        badge: renderStatusPill(onlineCount === routers.length ? "All Nodes Healthy" : "Degraded", onlineCount === routers.length ? "pos" : "warn"),
        actions: html`
          <button class="ha-ui-btn primary" ?disabled=${busy} @click=${onRefresh}>
            ${busy ? "Refreshing..." : "Refresh Mesh"}
          </button>
        `,
      })}

      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:12px">
        ${routers.map((r) => {
          const cpuTone = r.cpu_load >= 85 ? "neg" : r.cpu_load >= 65 ? "warn" : "pos";
          const memTone = r.mem_pct >= 85 ? "neg" : r.mem_pct >= 70 ? "warn" : "pos";
          return html`
            <div class="ha-glass-card interactive">
              <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;margin-bottom:10px">
                <div>
                  <strong style="font-size:1rem">${r.host}</strong>
                  <div style="font-size:0.78rem;color:var(--muted);margin-top:2px">${r.model} · ${r.firmware}</div>
                </div>
                ${renderStatusPill(r.online ? "Online" : "Offline", r.online ? "pos" : "neg")}
              </div>
              <div style="display:flex;justify-content:space-around;align-items:center;padding:8px 0">
                ${renderProgressRing(r.cpu_load ?? 0, "CPU", cpuTone, 64)}
                ${renderProgressRing(r.mem_pct ?? 0, "RAM", memTone, 64)}
                <div style="text-align:center">
                  <div class="ha-hero-eyebrow">Clients</div>
                  <div style="font-size:1.35rem;font-weight:800;margin-top:2px">${r.client_count}</div>
                  <div style="font-size:0.72rem;color:var(--muted)">Up ${fmtUptime(r.uptime)}</div>
                </div>
              </div>
            </div>
          `;
        })}
      </div>
    </div>
  `;
}
