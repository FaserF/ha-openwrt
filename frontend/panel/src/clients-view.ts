import { html, type TemplateResult } from "lit";
import {
  renderDataTableOrCards,
  renderEmptyState,
  renderSearchFilterBar,
  renderStatusPill,
} from "../../shared/ha-ui";
import type { ClientNode } from "../../shared/types";

function signalTone(sig: number | null): "pos" | "warn" | "neg" | "neutral" {
  if (sig === null || sig === undefined) return "neutral";
  if (sig >= -62) return "pos";
  if (sig >= -75) return "warn";
  return "neg";
}

export function renderOpenWrtClients(
  clients: ReadonlyArray<ClientNode>,
  query: string,
  bandFilter: string,
  onQueryChange: (q: string) => void,
  onBandChange: (b: string) => void,
): TemplateResult {
  const wiredCount = clients.filter((c) => !c.ssid).length;
  const wifiCount = clients.length - wiredCount;
  const q = query.trim().toLowerCase();

  const filtered = clients.filter((c) => {
    if (bandFilter === "wifi" && !c.ssid) return false;
    if (bandFilter === "wired" && Boolean(c.ssid)) return false;
    if (!q) return true;
    return (
      (c.hostname || "").toLowerCase().includes(q) ||
      (c.ip || "").includes(q) ||
      (c.mac || "").toLowerCase().includes(q) ||
      (c.ssid || "").toLowerCase().includes(q) ||
      (c.router_host || "").toLowerCase().includes(q)
    );
  });

  return html`
    <div class="ha-tab-enter">
      ${renderSearchFilterBar({
        query,
        placeholder: "Filter hostname, IP, MAC, SSID, or router...",
        onQueryChange,
        activeChip: bandFilter,
        onChipChange: onBandChange,
        chips: [
          { id: "all", label: "All Clients", count: clients.length },
          { id: "wifi", label: "Wi-Fi", count: wifiCount },
          { id: "wired", label: "Wired", count: wiredCount },
        ],
        countLabel: `${filtered.length} shown`,
      })}

      <div class="ha-glass-card">
        ${filtered.length === 0
          ? renderEmptyState({ title: "No Matching Clients", subtitle: "Try clearing the search query or filter." })
          : renderDataTableOrCards(
              filtered,
              [
                { key: "host", label: "Hostname", render: (c) => html`<strong>${c.hostname || "Unknown"}</strong>` },
                { key: "ip", label: "IP", render: (c) => html`<code>${c.ip || "—"}</code>` },
                { key: "mac", label: "MAC", render: (c) => html`<span style="font-size:0.78rem;color:var(--muted)">${c.mac}</span>` },
                { key: "ssid", label: "Network", render: (c) => renderStatusPill(c.ssid || "Wired", c.ssid ? "accent" : "neutral") },
                { key: "sig", label: "Signal", render: (c) => renderStatusPill(c.signal !== null ? `${c.signal} dBm` : "—", signalTone(c.signal)) },
                { key: "router", label: "Node", render: (c) => c.router_host },
              ],
              (c) => html`
                <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:4px">
                  <strong>${c.hostname || c.ip || c.mac}</strong>
                  ${renderStatusPill(c.ssid || "Wired", c.ssid ? "accent" : "neutral")}
                </div>
                <div style="font-size:0.78rem;color:var(--muted)">${c.ip} · ${c.mac}</div>
                <div style="display:flex;justify-content:space-between;align-items:center;margin-top:6px;font-size:0.78rem">
                  <span>Node: ${c.router_host}</span>
                  ${c.signal !== null ? renderStatusPill(`${c.signal} dBm`, signalTone(c.signal)) : ""}
                </div>
              `,
            )}
      </div>
    </div>
  `;
}
