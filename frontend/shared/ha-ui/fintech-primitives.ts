import { html, nothing, svg, type TemplateResult } from "lit";
import type { HaStatusTone } from "./primitives";

export { haFintechStyles } from "./fintech-primitives-styles";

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

export interface GreetingHeaderOptions {
  greeting: string;
  subtitle?: string;
  statusPill?: {
    label: string;
    tone: HaStatusTone;
    onClick?: () => void;
  };
}

/** Render a calm personal greeting header with optional tappable status pill. */
export function renderGreetingHeader(opts: GreetingHeaderOptions): TemplateResult {
  const toneClass = opts.statusPill?.tone === "neutral" || !opts.statusPill ? "" : opts.statusPill.tone;
  return html`
    <div class="ha-greeting-bar">
      <div style="min-width:0;">
        <h2 class="ha-greeting-title">${opts.greeting}</h2>
        ${opts.subtitle ? html`<p class="ha-greeting-sub">${opts.subtitle}</p>` : nothing}
      </div>
      ${opts.statusPill
        ? html`
            <button
              type="button"
              class="ha-status-pill ${toneClass}"
              @click=${() => opts.statusPill?.onClick?.()}
            >
              <span class="ha-status-dot" aria-hidden="true"></span>
              <span>${opts.statusPill.label}</span>
            </button>
          `
        : nothing}
    </div>
  `;
}

export interface BriefingItem {
  id: string;
  tone: HaStatusTone;
  text: string;
  actionLabel?: string;
  onClick?: () => void;
}

/** Render a calm personal briefing / coaching insight strip. */
export function renderBriefingStrip(items: ReadonlyArray<BriefingItem>): TemplateResult {
  if (!items.length) return html``;
  return html`
    <div class="ha-briefing-strip">
      ${items.map((item) => {
        const dotCls =
          item.tone === "pos"
            ? "ha-briefing-dot pos"
            : item.tone === "warn"
              ? "ha-briefing-dot warn"
              : item.tone === "neg"
                ? "ha-briefing-dot neg"
                : "ha-briefing-dot";
        const body = html`
          <span class=${dotCls} aria-hidden="true"></span>
          <span style="flex:1;min-width:0;">
            <span>${item.text}</span>
            ${item.actionLabel
              ? html` <strong style="color:var(--accent);white-space:nowrap;">${item.actionLabel} ›</strong>`
              : nothing}
          </span>
        `;
        return item.onClick
          ? html`<button type="button" class="ha-briefing-item clickable" @click=${item.onClick}>${body}</button>`
          : html`<div class="ha-briefing-item">${body}</div>`;
      })}
    </div>
  `;
}

export interface DisclosureOptions {
  summary: string;
  badge?: string | number;
  open?: boolean;
  content: TemplateResult;
  onToggle?: (open: boolean) => void;
}

/** Render a calm collapsible disclosure section using `.ha-disclosure` styles. */
export function renderDisclosure(opts: DisclosureOptions): TemplateResult {
  return html`
    <details
      class="ha-disclosure"
      ?open=${Boolean(opts.open)}
      @toggle=${(ev: Event) => {
        const el = ev.currentTarget as HTMLDetailsElement;
        opts.onToggle?.(el.open);
      }}
    >
      <summary>
        <span>${opts.summary}</span>
        ${opts.badge !== undefined && opts.badge !== ""
          ? html`<span class="ha-status-pill" style="padding:2px 8px;font-size:0.72rem;">${opts.badge}</span>`
          : nothing}
      </summary>
      <div style="padding-top:8px;">${opts.content}</div>
    </details>
  `;
}

export interface EntityBadgeOptions {
  label: string;
  logoUrl?: string | null;
  fallbackText?: string;
  size?: number;
}

/** Render an initials or logo badge with graceful fallback when logoUrl fails to load. */
export function renderEntityBadge(opts: EntityBadgeOptions): TemplateResult {
  const size = opts.size ?? 32;
  const initials = (opts.fallbackText || opts.label || "?")
    .trim()
    .split(/[\s\-_]+/)
    .slice(0, 2)
    .map((p) => p[0] ?? "")
    .join("")
    .toUpperCase() || "?";
  return html`
    <span
      class="ha-brand-badge"
      style="width:${size}px;height:${size}px;min-width:${size}px;font-size:${Math.max(10, Math.round(size * 0.34))}px;"
      title=${opts.label}
      aria-hidden="true"
    >
      ${opts.logoUrl
        ? html`<img
            src=${opts.logoUrl}
            alt=""
            style="width:100%;height:100%;object-fit:cover;display:block;"
            @error=${(ev: Event) => {
              const img = ev.currentTarget as HTMLImageElement;
              const parent = img.parentElement;
              img.remove();
              if (parent) parent.textContent = initials;
            }}
          />`
        : initials}
    </span>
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
