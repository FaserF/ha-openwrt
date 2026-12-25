import { html, nothing, type TemplateResult } from "lit";
import {
  fmtBytes,
  renderDataTableOrCards,
  renderEmptyState,
  renderSearchFilterBar,
  renderStatusPill,
} from "@faserf/ha-ui";
import type { PanelStrings } from "../i18n";
import type { ClientNode } from "../types";

function signalTone(sig: number | null): "pos" | "warn" | "neg" | "neutral" {
  if (sig === null || sig === undefined) return "neutral";
  if (sig >= -62) return "pos";
  if (sig >= -75) return "warn";
  return "neg";
}

function sourceLabel(c: ClientNode, t: PanelStrings): string {
  if (c.source === "lease") return t.lease;
  if (c.source === "neighbor") return t.neighbor;
  return t.station;
}

export function renderOpenWrtClients(
  clients: ReadonlyArray<ClientNode>,
  query: string,
  bandFilter: string,
  t: PanelStrings,
  onQueryChange: (q: string) => void,
  onBandChange: (b: string) => void,
): TemplateResult {
  const wifiCount = clients.filter((c) => c.is_wireless || Boolean(c.ssid)).length;
  const leaseCount = clients.filter((c) => c.source === "lease").length;
  const wiredCount = clients.length - wifiCount;
  const q = query.trim().toLowerCase();

  const filtered = clients.filter((c) => {
    const isWifi = c.is_wireless || Boolean(c.ssid);
    if (bandFilter === "wifi" && !isWifi) return false;
    if (bandFilter === "wired" && isWifi) return false;
    if (bandFilter === "lease" && c.source !== "lease") return false;
    if (!q) return true;
    return (
      (c.hostname || "").toLowerCase().includes(q) ||
      (c.ip || "").includes(q) ||
      (c.mac || "").toLowerCase().includes(q) ||
      (c.ssid || "").toLowerCase().includes(q) ||
      (c.band || "").toLowerCase().includes(q) ||
      (c.router_host || "").toLowerCase().includes(q)
    );
  });

  const chips = [
    { id: "all", label: t.allClients, count: clients.length },
    { id: "wifi", label: t.wifi, count: wifiCount },
    { id: "wired", label: t.wired, count: wiredCount },
    ...(leaseCount > 0 ? [{ id: "lease", label: t.dhcpFallback, count: leaseCount }] : []),
  ];

  return html`
    <div class="ha-tab-enter ow-stack">
      ${renderSearchFilterBar({
        query,
        placeholder: t.searchClients,
        onQueryChange,
        activeChip: bandFilter,
        onChipChange: onBandChange,
        chips,
        countLabel: `${filtered.length} ${t.shown}`,
      })}

      <div class="ow-card-sm">
        ${filtered.length === 0
          ? renderEmptyState({ title: t.noClients, subtitle: t.noClientsSub })
          : renderDataTableOrCards(
              filtered,
              [
                {
                  key: "host",
                  label: "Hostname",
                  render: (c) => html`
                    <div>
                      <strong>${c.hostname || t.unknown}</strong>
                      ${c.source && c.source !== "station"
                        ? html` <span class="ow-chip-gap">${renderStatusPill(sourceLabel(c, t), "neutral")}</span>`
                        : nothing}
                    </div>
                  `,
                },
                { key: "ip", label: "IP", render: (c) => html`<code>${c.ip || "—"}</code>` },
                {
                  key: "mac",
                  label: "MAC",
                  render: (c) => html`<span class="ow-sub-plain">${c.mac || "—"}</span>`,
                },
                {
                  key: "net",
                  label: "Network",
                  render: (c) =>
                    renderStatusPill(
                      c.ssid || c.band || (c.is_wireless ? t.wifi : t.wired),
                      c.ssid || c.is_wireless ? "accent" : "neutral",
                    ),
                },
                {
                  key: "sig",
                  label: "Signal",
                  render: (c) =>
                    renderStatusPill(c.signal !== null ? `${c.signal} dBm` : "—", signalTone(c.signal)),
                },
                {
                  key: "traffic",
                  label: "RX / TX",
                  render: (c) =>
                    c.rx_bytes != null || c.tx_bytes != null
                      ? html`<span class="ow-sub-plain">${fmtBytes(c.rx_bytes ?? 0)} / ${fmtBytes(c.tx_bytes ?? 0)}</span>`
                      : "—",
                },
                { key: "router", label: "Node", render: (c) => c.router_host },
              ],
              (c) => html`
                <div class="ow-card-head">
                  <strong>${c.hostname || c.ip || c.mac || t.unknown}</strong>
                  ${renderStatusPill(
                    c.ssid || c.band || (c.is_wireless ? t.wifi : t.wired),
                    c.ssid || c.is_wireless ? "accent" : "neutral",
                  )}
                </div>
                <div class="ow-sub-plain">${c.ip || "—"} · ${c.mac || "—"}</div>
                <div class="ow-card-foot">
                  <span>${c.router_host} · ${sourceLabel(c, t)}</span>
                  ${c.signal !== null ? renderStatusPill(`${c.signal} dBm`, signalTone(c.signal)) : nothing}
                </div>
              `,
            )}
      </div>
    </div>
  `;
}
