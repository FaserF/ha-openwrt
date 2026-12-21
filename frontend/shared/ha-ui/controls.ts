import { css, html, nothing, type TemplateResult } from "lit";
import { type HaStatusTone, renderStatusPill } from "./primitives";

export const haControlStyles = css`
  .ha-filter-bar {
    display: flex;
    flex-direction: column;
    gap: 10px;
    margin-bottom: 12px;
  }
  .ha-filter-top {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }
  .ha-search-wrap {
    position: relative;
    flex: 1 1 220px;
    min-width: 0;
  }
  .ha-search-input {
    width: 100%;
    min-height: var(--faserf-tap-min, 44px);
    padding: 9px 12px 9px 34px;
    border-radius: var(--faserf-radius-sm, 10px);
    border: 1px solid var(--faserf-border, var(--border));
    background: var(--faserf-surface, var(--surface));
    color: var(--faserf-text, var(--primary-text-color));
    font: inherit;
    font-size: 0.86rem;
    transition: border-color 150ms ease, box-shadow 150ms ease;
  }
  .ha-search-input:focus-visible {
    border-color: var(--faserf-accent, var(--accent));
    outline: 2px solid var(--faserf-focus-ring, var(--accent));
    outline-offset: 2px;
  }
  .ha-search-icon {
    position: absolute;
    left: 11px;
    top: 50%;
    transform: translateY(-50%);
    color: var(--muted);
    pointer-events: none;
  }
  .ha-chip-row {
    display: flex;
    align-items: center;
    gap: 6px;
    overflow-x: auto;
    padding-bottom: 2px;
    scrollbar-width: none;
  }
  .ha-chip-row::-webkit-scrollbar {
    display: none;
  }
  .ha-chip {
    border: 1px solid var(--faserf-border, var(--border));
    background: var(--faserf-surface, var(--surface));
    color: var(--faserf-text-muted, var(--muted));
    border-radius: 999px;
    min-height: var(--faserf-tap-min, 44px);
    padding: 6px 14px;
    font: inherit;
    font-size: 0.78rem;
    font-weight: 600;
    cursor: pointer;
    white-space: nowrap;
    display: inline-flex;
    align-items: center;
    transition: all 160ms var(--ha-ui-spring);
  }
  .ha-chip.active {
    background: var(--faserf-accent-soft, color-mix(in oklch, var(--accent) 16%, transparent));
    color: var(--faserf-accent-text, var(--accent));
    border-color: color-mix(in oklch, var(--faserf-accent, var(--accent)) 45%, transparent);
  }
  .ha-seg {
    display: inline-flex;
    padding: 3px;
    border-radius: 12px;
    background: var(--surface-2);
    border: 1px solid var(--ha-ui-glass-border);
    gap: 2px;
  }
  .ha-seg button {
    border: none;
    border-radius: 9px;
    padding: 6px 12px;
    background: transparent;
    color: var(--muted);
    font: inherit;
    font-size: 0.78rem;
    font-weight: 600;
    cursor: pointer;
    transition: background 150ms ease, color 150ms ease;
  }
  .ha-seg button.active {
    background: var(--ha-ui-glass-elevated);
    color: var(--primary-text-color);
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.14);
  }
  .ha-prog-track {
    height: 8px;
    border-radius: 999px;
    background: var(--surface-2);
    overflow: hidden;
  }
  .ha-prog-fill {
    height: 100%;
    border-radius: 999px;
    background: var(--accent);
    transition: width 320ms var(--ha-ui-spring);
  }
  .ha-prog-fill.pos { background: var(--pos); }
  .ha-prog-fill.warn { background: var(--warn); }
  .ha-prog-fill.neg { background: var(--neg); }

  .ha-table-wrap {
    overflow-x: auto;
    border-radius: 12px;
  }
  .ha-data-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.85rem;
  }
  .ha-data-table th {
    text-align: left;
    font-size: 0.74rem;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--muted);
    padding: 9px 10px;
    border-bottom: 1px solid var(--ha-ui-glass-border);
    white-space: nowrap;
  }
  .ha-data-table td {
    padding: 10px;
    border-bottom: 1px solid color-mix(in srgb, var(--ha-ui-glass-border) 65%, transparent);
    vertical-align: middle;
  }
  .ha-data-table tr:last-child td {
    border-bottom: none;
  }
  .ha-data-table tr:hover td {
    background: color-mix(in srgb, var(--surface-2) 60%, transparent);
  }
  .ha-mobile-cards {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .ha-mobile-card {
    padding: 12px;
    border-radius: var(--faserf-radius-md, 14px);
    background: var(--faserf-surface, var(--surface));
    border: 1px solid var(--faserf-border, var(--border));
  }
  @media (min-width: 640px) {
    .ha-mobile-cards {
      display: none;
    }
  }
  @media (max-width: 639px) {
    .ha-table-wrap {
      display: none;
    }
  }

  .ha-drawer-backdrop {
    position: fixed;
    inset: 0;
    z-index: 65;
    background: rgba(0, 0, 0, 0.52);
    backdrop-filter: blur(6px);
    -webkit-backdrop-filter: blur(6px);
    display: flex;
    justify-content: flex-end;
    align-items: flex-end;
  }
  .ha-drawer {
    width: 100%;
    max-height: 88dvh;
    overflow-y: auto;
    overscroll-behavior: contain;
    border-radius: 20px 20px 0 0;
    background: var(--ha-ui-glass-elevated);
    border-top: 1px solid var(--ha-ui-glass-border);
    box-shadow: var(--ha-ui-shadow-float);
    padding: 18px 18px calc(18px + env(safe-area-inset-bottom, 0px));
    animation: ha-modal-in 220ms var(--ha-ui-spring) both;
  }
  @media (min-width: 640px) {
    .ha-drawer-backdrop {
      align-items: stretch;
    }
    .ha-drawer {
      width: min(440px, 92vw);
      height: 100%;
      max-height: 100%;
      border-radius: 20px 0 0 20px;
      border-top: none;
      border-left: 1px solid var(--ha-ui-glass-border);
      padding: 20px;
    }
  }

  .ha-pulse {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 0.76rem;
    color: var(--muted);
  }
  .ha-pulse-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--pos);
    box-shadow: 0 0 0 3px color-mix(in srgb, var(--pos) 22%, transparent);
  }
  .ha-pulse-dot.off {
    background: var(--neg);
    box-shadow: 0 0 0 3px color-mix(in srgb, var(--neg) 22%, transparent);
  }
`;

export interface FilterChipOption {
  id: string;
  label: string;
  count?: number;
}

export interface SearchFilterBarOptions {
  query: string;
  placeholder?: string;
  onQueryChange: (q: string) => void;
  chips?: ReadonlyArray<FilterChipOption>;
  activeChip?: string;
  onChipChange?: (id: string) => void;
  countLabel?: string;
  rightSlot?: TemplateResult;
}

/** Render search input + scrollable filter chips + count badge. */
export function renderSearchFilterBar(opts: SearchFilterBarOptions): TemplateResult {
  return html`
    <div class="ha-filter-bar">
      <div class="ha-filter-top">
        <div class="ha-search-wrap">
          <svg class="ha-search-icon" width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
            <path d="M15.5 14h-.79l-.28-.27A6.47 6.47 0 0 0 16 9.5 6.5 6.5 0 1 0 9.5 16c1.61 0 3.09-.59 4.23-1.57l.27.28v.79l5 4.99L20.49 19l-4.99-5zm-6 0C7.01 14 5 11.99 5 9.5S7.01 5 9.5 5 14 7.01 14 9.5 11.99 14 9.5 14z"/>
          </svg>
          <input
            class="ha-search-input"
            type="search"
            data-ha-search
            placeholder=${opts.placeholder ?? "Search..."}
            .value=${opts.query}
            @input=${(e: Event) => opts.onQueryChange((e.target as HTMLInputElement).value)}
          />
        </div>
        ${opts.countLabel ? renderStatusPill(opts.countLabel, "neutral") : nothing}
        ${opts.rightSlot ?? nothing}
      </div>
      ${opts.chips?.length && opts.onChipChange
        ? html`
            <div class="ha-chip-row" role="tablist">
              ${opts.chips.map(
                (c) => html`
                  <button
                    type="button"
                    class="ha-chip ${opts.activeChip === c.id ? "active" : ""}"
                    @click=${() => opts.onChipChange?.(c.id)}
                  >
                    ${c.label}${c.count !== undefined ? ` (${c.count})` : ""}
                  </button>
                `,
              )}
            </div>
          `
        : nothing}
    </div>
  `;
}

export interface SegmentedOption<T extends string = string> {
  id: T;
  label: string;
}

/** Render a glass segmented control pill switcher. */
export function renderSegmentedControl<T extends string>(
  options: ReadonlyArray<SegmentedOption<T>>,
  activeId: T,
  onSelect: (id: T) => void,
  ariaLabel = "View options",
): TemplateResult {
  return html`
    <div class="ha-seg" role="group" aria-label=${ariaLabel}>
      ${options.map(
        (opt) => html`
          <button
            class=${activeId === opt.id ? "active" : ""}
            aria-pressed=${activeId === opt.id ? "true" : "false"}
            @click=${() => onSelect(opt.id)}
          >
            ${opt.label}
          </button>
        `,
      )}
    </div>
  `;
}

/** Render a horizontal progress bar with threshold tone. */
export function renderProgressBar(pct: number, tone: HaStatusTone = "accent"): TemplateResult {
  const clamped = Math.max(0, Math.min(100, Number.isFinite(pct) ? pct : 0));
  return html`
    <div class="ha-prog-track" role="progressbar" aria-valuenow=${Math.round(clamped)} aria-valuemin="0" aria-valuemax="100">
      <div class="ha-prog-fill ${tone === "neutral" ? "" : tone}" style="width:${clamped}%"></div>
    </div>
  `;
}

/** Render an animated SVG progress ring. */
export function renderProgressRing(
  pct: number,
  label: string,
  tone: HaStatusTone = "accent",
  sizePx = 64,
): TemplateResult {
  const clamped = Math.max(0, Math.min(100, Number.isFinite(pct) ? pct : 0));
  const r = 24;
  const c = 2 * Math.PI * r;
  const offset = c - (clamped / 100) * c;
  const strokeVar = tone === "pos" ? "var(--pos)" : tone === "warn" ? "var(--warn)" : tone === "neg" ? "var(--neg)" : "var(--accent)";
  return html`
    <div style="display:inline-flex;flex-direction:column;align-items:center;gap:4px">
      <svg width=${sizePx} height=${sizePx} viewBox="0 0 60 60" aria-label="${label}: ${Math.round(clamped)}%">
        <circle cx="30" cy="30" r=${r} fill="none" stroke="var(--surface-2)" stroke-width="6" />
        <circle
          cx="30"
          cy="30"
          r=${r}
          fill="none"
          stroke=${strokeVar}
          stroke-width="6"
          stroke-linecap="round"
          stroke-dasharray=${c}
          stroke-dashoffset=${offset}
          transform="rotate(-90 30 30)"
          style="transition: stroke-dashoffset 320ms var(--ha-ui-spring)"
        />
        <text x="30" y="34" text-anchor="middle" fill="var(--primary-text-color)" font-size="13" font-weight="700">
          ${Math.round(clamped)}%
        </text>
      </svg>
      <span style="font-size:0.72rem;color:var(--muted);font-weight:600">${label}</span>
    </div>
  `;
}

export interface TableColumn<T> {
  key: string;
  label: string;
  render: (row: T) => TemplateResult | string;
}

/** Render a desktop table that automatically morphs into mobile cards below 640px. */
export function renderDataTableOrCards<T>(
  rows: ReadonlyArray<T>,
  columns: ReadonlyArray<TableColumn<T>>,
  renderMobileCard: (row: T) => TemplateResult,
): TemplateResult {
  return html`
    <div class="ha-table-wrap">
      <table class="ha-data-table">
        <thead>
          <tr>${columns.map((col) => html`<th>${col.label}</th>`)}</tr>
        </thead>
        <tbody>
          ${rows.map((row) => html`<tr>${columns.map((col) => html`<td>${col.render(row)}</td>`)}</tr>`)}
        </tbody>
      </table>
    </div>
    <div class="ha-mobile-cards">
      ${rows.map((row) => html`<div class="ha-mobile-card">${renderMobileCard(row)}</div>`)}
    </div>
  `;
}

export interface DrawerOptions {
  open: boolean;
  title: string;
  onClose: () => void;
  body: TemplateResult;
  footer?: TemplateResult;
}

/** Render a mobile bottom-sheet / desktop slide-over drawer. */
export function renderDrawer(opts: DrawerOptions): TemplateResult | typeof nothing {
  if (!opts.open) return nothing;
  return html`
    <div
      class="ha-drawer-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label=${opts.title}
      @click=${(e: Event) => {
        if (e.target === e.currentTarget) opts.onClose();
      }}
    >
      <div class="ha-drawer gpu-layer">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:14px">
          <h3 style="margin:0;font-size:1.04rem;font-weight:700">${opts.title}</h3>
          <button class="ha-icon-btn" aria-label="Close" @click=${opts.onClose}>✕</button>
        </div>
        <div>${opts.body}</div>
        ${opts.footer ? html`<div style="margin-top:14px;display:flex;justify-content:flex-end;gap:8px">${opts.footer}</div>` : nothing}
      </div>
    </div>
  `;
}

/** Render a glass toast notification with optional action button. */
export function renderToast(
  message: string,
  tone: "info" | "ok" | "err" = "info",
  actionLabel?: string,
  onAction?: () => void,
  onDismiss?: () => void,
): TemplateResult | typeof nothing {
  if (!message) return nothing;
  return html`
    <div class="ha-toast ${tone === "info" ? "" : tone}" role="status" aria-live="polite">
      <span>${message}</span>
      <div style="display:flex;align-items:center;gap:6px">
        ${actionLabel && onAction
          ? html`<button class="ha-ui-btn" style="padding:4px 10px;font-size:0.76rem" @click=${onAction}>${actionLabel}</button>`
          : nothing}
        ${onDismiss
          ? html`<button class="ha-icon-btn" style="min-width:var(--faserf-tap-min,44px);min-height:var(--faserf-tap-min,44px)" aria-label="Dismiss" @click=${onDismiss}>✕</button>`
          : nothing}
      </div>
    </div>
  `;
}

/** Render a live connection status pulse indicator. */
export function renderConnectionPulse(online: boolean, label?: string): TemplateResult {
  return html`
    <span class="ha-pulse">
      <span class="ha-pulse-dot ${online ? "" : "off"}" aria-hidden="true"></span>
      <span>${label ?? (online ? "Connected" : "Offline")}</span>
    </span>
  `;
}
