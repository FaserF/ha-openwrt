import { css, html, nothing, svg, type TemplateResult } from "lit";
import type { HaStatusTone } from "./primitives";

/**
 * v4.0 Consumer Neo-Fintech UI primitives (Bento KPI + Sparkline, Privacy Mask,
 * Safe-to-Spend Gauge, Sticky Grouped Headers, Safe-Area FAB, Sync Pill).
 */
export const haFintechStyles = css`
  .ha-bento-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 10px;
    margin-bottom: 14px;
  }

  @media (min-width: 720px) {
    .ha-bento-grid {
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 12px;
    }
  }

  .ha-bento-card {
    position: relative;
    display: flex;
    flex-direction: column;
    gap: 4px;
    padding: 14px;
    border-radius: 16px;
    background: var(--ha-ui-glass-bg);
    border: 1px solid var(--ha-ui-hairline, var(--ha-ui-glass-border));
    box-shadow: var(--ha-ui-glass-highlight), 0 4px 16px rgba(0, 0, 0, 0.06);
    backdrop-filter: var(--ha-ui-glass-blur);
    -webkit-backdrop-filter: var(--ha-ui-glass-blur);
    min-width: 0;
    transition: transform var(--ha-ui-spring-fast), border-color 160ms ease;
  }

  .ha-bento-card.clickable {
    cursor: pointer;
    text-align: left;
    font: inherit;
    color: inherit;
    width: 100%;
  }

  .ha-bento-card.clickable:hover {
    border-color: color-mix(in srgb, var(--accent) 42%, var(--ha-ui-glass-border));
    transform: translate3d(0, -1px, 0);
  }

  .ha-bento-top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 6px;
  }

  .ha-bento-label {
    font-size: 0.72rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.045em;
    color: var(--muted);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .ha-bento-val {
    font-size: clamp(1.12rem, 2.2vw, 1.38rem);
    font-weight: 800;
    letter-spacing: -0.025em;
    font-variant-numeric: tabular-nums;
    line-height: 1.15;
  }

  .ha-bento-foot {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    margin-top: auto;
    padding-top: 2px;
  }

  .ha-bento-sub {
    font-size: 0.75rem;
    color: var(--muted);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .ha-sparkline {
    width: 64px;
    height: 22px;
    flex-shrink: 0;
    overflow: visible;
  }

  .ha-sts-card {
    display: flex;
    flex-direction: column;
    gap: 10px;
    padding: 16px;
    border-radius: 16px;
    background: var(--ha-ui-glass-bg);
    border: 1px solid var(--ha-ui-hairline, var(--ha-ui-glass-border));
    box-shadow: var(--ha-ui-glass-highlight);
    backdrop-filter: var(--ha-ui-glass-blur);
    -webkit-backdrop-filter: var(--ha-ui-glass-blur);
  }

  .ha-sts-head {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 10px;
    flex-wrap: wrap;
  }

  .ha-sts-val {
    font-size: 1.65rem;
    font-weight: 800;
    letter-spacing: -0.03em;
    font-variant-numeric: tabular-nums;
  }

  .ha-sts-track {
    position: relative;
    height: 10px;
    border-radius: 999px;
    background: var(--surface-2);
    overflow: hidden;
  }

  .ha-sts-fill {
    height: 100%;
    border-radius: 999px;
    background: var(--ha-ui-gain, #10b981);
    transition: width 360ms var(--ha-ui-spring);
  }

  .ha-sts-fill.warn {
    background: var(--warn, #f59e0b);
  }

  .ha-sts-fill.neg {
    background: var(--ha-ui-loss, #ef4444);
  }

  .ha-sts-meta {
    display: flex;
    justify-content: space-between;
    gap: 8px;
    font-size: 0.78rem;
    color: var(--muted);
    flex-wrap: wrap;
  }

  .ha-group-header {
    position: sticky;
    top: 56px;
    z-index: 5;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    padding: 7px 10px;
    margin: 8px 0 2px;
    border-radius: 10px;
    font-size: 0.76rem;
    font-weight: 700;
    letter-spacing: 0.02em;
    color: var(--muted);
    background: color-mix(in srgb, var(--surface) 88%, transparent);
    backdrop-filter: blur(12px);
    -webkit-backdrop-filter: blur(12px);
    border: 1px solid var(--ha-ui-hairline, transparent);
  }

  .ha-fab {
    position: fixed;
    right: 18px;
    bottom: calc(84px + env(safe-area-inset-bottom, 0px));
    z-index: 36;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 7px;
    height: 52px;
    min-width: 52px;
    padding: 0 18px;
    border: none;
    border-radius: 999px;
    background: var(--accent, #03a9f4);
    color: var(--accent-fg, #ffffff);
    font: inherit;
    font-size: 0.88rem;
    font-weight: 700;
    cursor: pointer;
    box-shadow: var(--faserf-fab-shadow, 0 10px 28px rgba(3, 169, 244, 0.38));
    touch-action: manipulation;
    transition: transform 140ms var(--ha-ui-spring), filter 140ms ease;
  }

  .ha-fab:hover {
    filter: brightness(1.06);
    transform: translate3d(0, -2px, 0);
  }

  .ha-fab:active {
    transform: scale(0.95);
  }

  @media (min-width: 960px) {
    .ha-fab {
      right: 28px;
      bottom: 28px;
    }
  }

  .ha-sync-bar {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    padding: 4px 10px;
    border-radius: 999px;
    border: 1px solid var(--ha-ui-hairline, var(--border));
    background: var(--surface-2);
    font-size: 0.75rem;
    color: var(--muted);
  }

  .ha-sync-bar button {
    border: none;
    background: transparent;
    color: var(--accent);
    font: inherit;
    font-weight: 700;
    cursor: pointer;
    padding: 0 2px;
  }
`;

export interface BentoKpiOptions {
  label: string;
  value: string;
  sub?: string;
  delta?: string;
  deltaTone?: HaStatusTone;
  sparkline?: number[];
  privacy?: boolean;
  onClick?: () => void;
}

function buildSparklineSvg(points: number[], tone: HaStatusTone = "accent"): TemplateResult {
  if (points.length < 2) return html``;
  const min = Math.min(...points);
  const max = Math.max(...points);
  const span = max - min || 1;
  const w = 64;
  const h = 22;
  const coords = points.map((v, i) => {
    const x = (i / (points.length - 1)) * w;
    const y = h - 2 - ((v - min) / span) * (h - 4);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });
  const color =
    tone === "pos"
      ? "var(--ha-ui-gain, #10b981)"
      : tone === "neg"
        ? "var(--ha-ui-loss, #ef4444)"
        : tone === "warn"
          ? "var(--warn, #f59e0b)"
          : "var(--accent, #03a9f4)";
  return svg`
    <svg class="ha-sparkline" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true">
      <polyline fill="none" stroke=${color} stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" points=${coords.join(" ")} />
    </svg>
  `;
}

/** Render a Neo-Fintech Bento KPI tile with optional delta pill, sparkline, and privacy mask. */
export function renderBentoKpiCard(opts: BentoKpiOptions): TemplateResult {
  const tone = opts.deltaTone ?? "neutral";
  const valClass = opts.privacy ? "ha-bento-val privacy-val" : "ha-bento-val";
  const inner = html`
    <div class="ha-bento-top">
      <span class="ha-bento-label">${opts.label}</span>
      ${opts.delta
        ? html`<span class="ha-ui-pill ${tone === "neutral" ? "" : tone}" style="font-size:0.68rem;padding:2px 7px;">${opts.delta}</span>`
        : nothing}
    </div>
    <div class=${valClass}>${opts.value}</div>
    <div class="ha-bento-foot">
      <span class="ha-bento-sub">${opts.sub ?? ""}</span>
      ${opts.sparkline && opts.sparkline.length >= 2 ? buildSparklineSvg(opts.sparkline, tone) : nothing}
    </div>
  `;
  if (opts.onClick) {
    return html`<button type="button" class="ha-bento-card clickable" @click=${opts.onClick}>${inner}</button>`;
  }
  return html`<div class="ha-bento-card">${inner}</div>`;
}

/** Render eye / eye-off Privacy Blur Mode toggle button. */
export function renderPrivacyToggle(
  hidden: boolean,
  onToggle: () => void,
  label = "Toggle privacy blur",
): TemplateResult {
  return html`
    <button
      type="button"
      class="ha-icon-btn"
      title=${label}
      aria-label=${label}
      aria-pressed=${hidden ? "true" : "false"}
      @click=${onToggle}
    >
      ${hidden
        ? svg`<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94"/><path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19"/><line x1="1" y1="1" x2="23" y2="23"/></svg>`
        : svg`<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>`}
    </button>
  `;
}

export interface SafeToSpendOptions {
  label: string;
  availableText: string;
  dailyText: string;
  daysLeftText: string;
  ratio: number;
  tone?: HaStatusTone;
  privacy?: boolean;
}

/** Render a Finanzguru-style Safe-to-Spend ("Frei verfügbares Einkommen") gauge card. */
export function renderSafeToSpendGauge(opts: SafeToSpendOptions): TemplateResult {
  const pct = Math.max(0, Math.min(100, Math.round(opts.ratio * 100)));
  const tone = opts.tone ?? (pct < 20 ? "neg" : pct < 45 ? "warn" : "pos");
  const fillClass = tone === "neg" ? "ha-sts-fill neg" : tone === "warn" ? "ha-sts-fill warn" : "ha-sts-fill";
  return html`
    <div class="ha-sts-card">
      <div class="ha-sts-head">
        <div>
          <div class="ha-bento-label">${opts.label}</div>
          <div class="ha-sts-val ${opts.privacy ? "privacy-val" : ""}">${opts.availableText}</div>
        </div>
        <span class="ha-ui-pill ${tone === "neutral" ? "" : tone} ${opts.privacy ? "privacy-val" : ""}">${opts.dailyText}</span>
      </div>
      <div class="ha-sts-track" role="progressbar" aria-valuenow=${pct} aria-valuemin="0" aria-valuemax="100">
        <div class=${fillClass} style="width:${pct}%"></div>
      </div>
      <div class="ha-sts-meta">
        <span>${opts.daysLeftText}</span>
        <span class="faserf-num">${pct}%</span>
      </div>
    </div>
  `;
}

/** Render a sticky date/category section header with optional right subtotal. */
export function renderGroupedListHeader(opts: {
  label: string;
  rightText?: string;
  privacy?: boolean;
}): TemplateResult {
  return html`
    <div class="ha-group-header">
      <span>${opts.label}</span>
      ${opts.rightText
        ? html`<span class="faserf-num ${opts.privacy ? "privacy-val" : ""}">${opts.rightText}</span>`
        : nothing}
    </div>
  `;
}

/** Render a safe-area-aware Floating Action Button. */
export function renderFab(opts: {
  label: string;
  icon?: TemplateResult;
  onClick: () => void;
  compact?: boolean;
}): TemplateResult {
  const defaultIcon = svg`<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/></svg>`;
  return html`
    <button type="button" class="ha-fab" aria-label=${opts.label} title=${opts.label} @click=${opts.onClick}>
      ${opts.icon ?? defaultIcon}
      ${opts.compact ? nothing : html`<span>${opts.label}</span>`}
    </button>
  `;
}

/** Render a compact manual refresh / sync status pill. */
export function renderPullToRefreshBar(opts: {
  busy: boolean;
  lastUpdated?: string;
  refreshLabel?: string;
  onRefresh: () => void;
}): TemplateResult {
  return html`
    <div class="ha-sync-bar" role="status" aria-live="polite">
      <span>${opts.busy ? "Syncing..." : opts.lastUpdated ? opts.lastUpdated : "Synced"}</span>
      <button type="button" ?disabled=${opts.busy} @click=${opts.onRefresh}>
        ${opts.refreshLabel ?? "Refresh"}
      </button>
    </div>
  `;
}

export interface SilentRefreshOptions {
  intervalMs: number;
  load: (silent: boolean) => Promise<void>;
  onStateChange?: () => void;
  pauseWhenHidden?: boolean;
}

/**
 * Background polling controller for Lit panels that avoids scroll jumps.
 * Shows loading state only on the first empty load; subsequent ticks run with `silent = true`.
 */
export class SilentRefreshController {
  busy = false;
  hasLoaded = false;
  lastUpdated = "";
  private _timer: number | null = null;
  private _inFlight = false;
  private readonly _opts: SilentRefreshOptions;

  constructor(opts: SilentRefreshOptions) {
    this._opts = opts;
  }

  start(): void {
    this.stop();
    void this.refresh(!this.hasLoaded ? false : true);
    if (this._opts.intervalMs > 0) {
      this._timer = globalThis.window.setInterval(() => {
        if (this._opts.pauseWhenHidden !== false && globalThis.document?.hidden) return;
        void this.refresh(true);
      }, this._opts.intervalMs);
    }
  }

  stop(): void {
    if (this._timer !== null) {
      globalThis.window.clearInterval(this._timer);
      this._timer = null;
    }
  }

  async refresh(silent = true): Promise<void> {
    if (this._inFlight) return;
    this._inFlight = true;
    this.busy = true;
    if (!silent) this._opts.onStateChange?.();
    try {
      await this._opts.load(silent);
      this.hasLoaded = true;
      this.lastUpdated = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    } finally {
      this._inFlight = false;
      this.busy = false;
      this._opts.onStateChange?.();
    }
  }
}
