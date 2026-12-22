/**
 * @faserf/ha-ui Filterable Log Viewer primitive (v6.2).
 */
import { css, html, type TemplateResult } from "lit";
import { fmtDateTime } from "@faserf/ui-core";
import { renderEmptyState } from "./primitives";

export type LogLevel = "debug" | "info" | "warning" | "error";

export interface HaLogEntry {
  timestamp?: string | number | Date;
  level: LogLevel;
  origin?: "frontend" | "backend";
  source?: string;
  trace_id?: string;
  message: string;
}

export interface HaLogViewerOptions {
  entries: ReadonlyArray<HaLogEntry>;
  query: string;
  levelFilter: LogLevel | "all";
  paused?: boolean;
  onQuery: (q: string) => void;
  onLevelFilter: (level: LogLevel | "all") => void;
  onTogglePause?: () => void;
  onCopy?: (text: string) => void;
}

export const haLogViewerStyles = css`
  .ha-log-shell {
    background: var(--faserf-surface);
    border: 1px solid var(--faserf-border);
    border-radius: var(--faserf-radius-lg, 18px);
    overflow: hidden;
  }
  .ha-log-toolbar {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    align-items: center;
    padding: 10px 12px;
    border-bottom: 1px solid var(--faserf-border);
    background: var(--faserf-surface-2);
  }
  .ha-log-list {
    max-height: 420px;
    overflow: auto;
    font-family: var(--faserf-font-mono);
    font-size: var(--faserf-text-xs, 0.78rem);
  }
  .ha-log-row {
    display: grid;
    grid-template-columns: auto auto 1fr;
    gap: 8px;
    padding: 6px 12px;
    border-bottom: 1px solid var(--faserf-border);
    align-items: baseline;
  }
  .ha-log-row:last-child {
    border-bottom: none;
  }
  .ha-log-lvl {
    font-weight: 700;
    text-transform: uppercase;
    font-size: 0.7rem;
  }
  .ha-log-lvl.error { color: var(--faserf-err); }
  .ha-log-lvl.warning { color: var(--faserf-warn); }
  .ha-log-lvl.info { color: var(--faserf-info); }
  .ha-log-lvl.debug { color: var(--faserf-text-muted); }
`;

export function renderLogViewer(opts: HaLogViewerOptions): TemplateResult {
  const q = opts.query.trim().toLowerCase();
  const filtered = opts.entries.filter((e) => {
    if (opts.levelFilter !== "all" && e.level !== opts.levelFilter) return false;
    if (!q) return true;
    return `${e.source ?? ""} ${e.message}`.toLowerCase().includes(q);
  });
  const plainText = filtered
    .map((e) => `[${e.level.toUpperCase()}] ${e.source ? `[${e.source}] ` : ""}${e.message}`)
    .join("\n");

  return html`
    <div class="ha-log-shell">
      <div class="ha-log-toolbar">
        <input
          type="search"
          aria-label="Filter logs"
          placeholder="Filter logs..."
          .value=${opts.query}
          @input=${(ev: Event) => opts.onQuery((ev.target as HTMLInputElement).value)}
          style="flex:1 1 180px;min-height:var(--faserf-tap-min,44px);padding:0 12px;border-radius:var(--faserf-radius-sm,10px);border:1px solid var(--faserf-border);background:var(--faserf-surface);color:var(--faserf-text);"
        />
        <select
          aria-label="Log level"
          .value=${opts.levelFilter}
          @change=${(ev: Event) => opts.onLevelFilter((ev.target as HTMLSelectElement).value as LogLevel | "all")}
          style="min-height:var(--faserf-tap-min,44px);padding:0 10px;border-radius:var(--faserf-radius-sm,10px);border:1px solid var(--faserf-border);background:var(--faserf-surface);color:var(--faserf-text);"
        >
          <option value="all">All levels</option>
          <option value="error">Error</option>
          <option value="warning">Warning</option>
          <option value="info">Info</option>
          <option value="debug">Debug</option>
        </select>
        ${opts.onTogglePause
          ? html`<button type="button" class="ha-chip ${opts.paused ? "active" : ""}" style="min-height:var(--faserf-tap-min,44px);" @click=${opts.onTogglePause}>${opts.paused ? "Resume" : "Pause"}</button>`
          : null}
        ${opts.onCopy
          ? html`<button type="button" class="ha-chip" style="min-height:var(--faserf-tap-min,44px);" @click=${() => opts.onCopy?.(plainText)}>Copy</button>`
          : null}
      </div>
      ${filtered.length === 0
        ? renderEmptyState({ title: "No matching log entries", subtitle: "Adjust filters or wait for new activity." })
        : html`
            <div class="ha-log-list" role="log" aria-live=${opts.paused ? "off" : "polite"}>
              ${filtered.map(
                (entry) => html`
                  <div class="ha-log-row">
                    <span class="ha-log-lvl ${entry.level}">${entry.level}</span>
                    <span class="faserf-num" style="color:var(--faserf-text-muted);white-space:nowrap;">
                      ${entry.timestamp ? fmtDateTime(entry.timestamp) : "—"}
                    </span>
                    <span style="word-break:break-word;">
                      ${entry.origin ? html`<span class="ha-log-lvl" style="margin-right:6px;color:var(--faserf-text-muted);">${entry.origin === "frontend" ? "FE" : "BE"}</span>` : null}
                      ${entry.source ? html`<strong style="color:var(--faserf-accent-text);">[${entry.source}]</strong> ` : null}
                      ${entry.trace_id ? html`<span style="margin-right:6px;color:var(--faserf-text-muted);">(${entry.trace_id})</span>` : null}
                      ${entry.message}
                    </span>
                  </div>
                `,
              )}
            </div>
          `}
    </div>
  `;
}
