import { html, nothing, svg } from "lit";
import type { HaLogEntry, HaNavItem, LogLevel, OverviewHassApi } from "@faserf/ha-ui";
import type { getStrings } from "./i18n";
import type { XraySnapshot } from "./types";

export type TabId = "overview" | "clients" | "wifi" | "dhcp" | "dns" | "router_sys" | "system";

export interface OpenWrtHass {
  locale?: { language?: string };
  states?: OverviewHassApi["states"];
  callWS<T = unknown>(msg: Record<string, unknown>): Promise<T>;
  callApi?<T = unknown>(method: string, path: string, data?: Record<string, unknown>): Promise<T>;
  callService?(
    domain: string,
    service: string,
    data?: Record<string, unknown>,
    target?: Record<string, unknown>,
    notifyOnError?: boolean,
    returnResponse?: boolean,
  ): Promise<unknown>;
}

export const OPENWRT_TOP_ICON = svg`<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><path d="M1 9l2 2c4.97-4.97 13.03-4.97 18 0l2-2C16.93 2.93 7.08 2.93 1 9zm8 8l3 3 3-3c-1.65-1.66-4.34-1.66-6 0zm-4-4l2 2c2.76-2.76 7.24-2.76 10 0l2-2C15.14 9.14 8.87 9.14 5 13z"/></svg>`;

export function buildPanelTabs(
  t: ReturnType<typeof getStrings>,
  snap: XraySnapshot | undefined,
): HaNavItem<Exclude<TabId, "system">>[] {
  const routers = snap?.routers ?? [];
  return [
    {
      id: "overview",
      label: t.overview,
      badge: routers.length || undefined,
      icon: svg`<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>`,
    },
    {
      id: "clients",
      label: t.clients,
      badge: snap?.clients?.length || undefined,
      icon: svg`<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="4" width="20" height="13" rx="2"/><path d="M8 21h8M12 17v4"/></svg>`,
    },
    {
      id: "wifi",
      label: t.wifi,
      badge: snap?.wireless?.length || undefined,
      icon: svg`<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 12.55a11 11 0 0 1 14.08 0M1.42 9a16 16 0 0 1 21.16 0M8.53 16.11a6 6 0 0 1 6.95 0M12 20h.01"/></svg>`,
    },
    {
      id: "dhcp",
      label: t.dhcp,
      icon: svg`<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="4" width="18" height="4" rx="1"/><rect x="3" y="10" width="18" height="4" rx="1"/><rect x="3" y="16" width="18" height="4" rx="1"/></svg>`,
    },
    {
      id: "dns",
      label: t.dns,
      icon: svg`<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><path d="M2 12h20M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/></svg>`,
    },
    {
      id: "router_sys",
      label: t.system,
      icon: svg`<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="3" width="20" height="8" rx="2"/><rect x="2" y="13" width="20" height="8" rx="2"/><path d="M6 7h.01M6 17h.01"/></svg>`,
    },
  ];
}

export function renderRouterPicker(
  snap: XraySnapshot | undefined,
  entryId: string,
  t: ReturnType<typeof getStrings>,
  onSelect: (entryId: string) => void,
) {
  const routers = snap?.routers ?? [];
  if (routers.length <= 1) return nothing;
  return html`
    <div style="margin-bottom:12px">
      <label style="display:inline-flex;align-items:center;gap:8px;font-size:0.86rem">
        ${t.router}
        <select
          style="min-height:40px;padding:4px 10px;border-radius:10px;border:1px solid var(--faserf-border,var(--border));background:var(--faserf-surface,var(--surface));color:inherit"
          .value=${entryId}
          @change=${(e: Event) => onSelect((e.target as HTMLSelectElement).value)}
        >
          ${routers.map(
            (r) => html`<option value=${r.entry_id} ?selected=${r.entry_id === entryId}>
              ${r.host}${r.model ? ` (${r.model})` : ""}
            </option>`,
          )}
        </select>
      </label>
    </div>
  `;
}

export async function fetchOpenWrtSystemLogs(
  hass: OpenWrtHass,
  entryId: string,
): Promise<HaLogEntry[]> {
  if (!hass.callService) return [];
  const res = (await hass.callService(
    "openwrt",
    "get_system_logs",
    { config_entry_id: entryId, lines: 120 },
    undefined,
    false,
    true,
  )) as { response?: { logs?: string[] | string }; logs?: string[] | string } | undefined;
  const raw = res?.response?.logs ?? res?.logs ?? [];
  const lines = Array.isArray(raw) ? raw : String(raw).split(/\r?\n/).filter(Boolean);
  return lines.map((line) => ({
    message: String(line),
    level: (/error|crit|emerg|fail/i.test(String(line))
      ? "error"
      : /warn/i.test(String(line))
        ? "warning"
        : "info") as LogLevel,
  }));
}
