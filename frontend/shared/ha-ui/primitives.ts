import { html, nothing, type TemplateResult } from "lit";
import { haUiPrimitiveStyles } from "./primitives-styles";

export { haUiPrimitiveStyles };

export type HaStatusTone = "pos" | "neg" | "warn" | "accent" | "neutral";

/** Render a glassmorphic status pill. */
export function renderStatusPill(label: string, tone: HaStatusTone = "neutral"): TemplateResult {
  return html`<span class="ha-ui-pill ${tone === "neutral" ? "" : tone}">${label}</span>`;
}

export interface HeroCardOptions {
  eyebrow: string;
  value: string;
  subtitle?: string;
  badge?: TemplateResult;
  actions?: TemplateResult;
}

/** Render a Revera-inspired hero summary card with ambient accent glow. */
export function renderHeroCard(opts: HeroCardOptions): TemplateResult {
  return html`
    <section class="ha-hero-card gpu-layer">
      <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap">
        <div>
          <div class="ha-hero-eyebrow">${opts.eyebrow}</div>
          <div class="ha-hero-value">${opts.value}</div>
          ${opts.subtitle ? html`<div class="ha-hero-sub">${opts.subtitle}</div>` : nothing}
        </div>
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
          ${opts.badge ?? nothing}
          ${opts.actions ?? nothing}
        </div>
      </div>
    </section>
  `;
}

/** Render shimmer skeleton KPI cards during initial data fetch. */
export function renderSkeletonCards(count = 4, heightPx = 88): TemplateResult {
  const items = Array.from({ length: count });
  return html`
    <div class="ha-kpi-grid" aria-busy="true" aria-label="Loading">
      ${items.map(() => html`<div class="ha-ui-skeleton" style="height:${heightPx}px"></div>`)}
    </div>
  `;
}

/** Render shimmer skeleton list rows during initial data fetch. */
export function renderSkeletonRows(count = 4, heightPx = 44): TemplateResult {
  const items = Array.from({ length: count });
  return html`
    <div style="display:flex;flex-direction:column;gap:8px" aria-busy="true">
      ${items.map(() => html`<div class="ha-ui-skeleton" style="height:${heightPx}px"></div>`)}
    </div>
  `;
}

export interface EmptyStateOptions {
  title: string;
  subtitle?: string;
  actionLabel?: string;
  onAction?: () => void;
}

/** Render a centered empty state with optional action button. */
export function renderEmptyState(opts: EmptyStateOptions): TemplateResult {
  return html`
    <div class="ha-ui-empty">
      <div class="ha-ui-empty-title">${opts.title}</div>
      ${opts.subtitle ? html`<div style="font-size:0.84rem;max-width:380px">${opts.subtitle}</div>` : nothing}
      ${opts.actionLabel && opts.onAction
        ? html`<button class="ha-ui-btn primary" @click=${opts.onAction}>${opts.actionLabel}</button>`
        : nothing}
    </div>
  `;
}

export interface GlassModalOptions {
  open: boolean;
  title: string;
  onClose: () => void;
  body: TemplateResult;
  footer?: TemplateResult;
}

/** Render an accessible glassmorphic modal dialog with Escape handling and focus restoration. */
export function renderGlassModal(opts: GlassModalOptions): TemplateResult | typeof nothing {
  if (!opts.open) return nothing;
  const opener = typeof document !== "undefined" ? (document.activeElement as HTMLElement | null) : null;
  const closeWithRestore = () => {
    opts.onClose();
    if (opener && typeof opener.focus === "function" && opener.isConnected) {
      queueMicrotask(() => opener.focus());
    }
  };
  return html`
    <div
      class="ha-ui-modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label=${opts.title}
      tabindex="-1"
      @keydown=${(ev: KeyboardEvent) => {
        if (ev.key === "Escape") {
          ev.stopPropagation();
          closeWithRestore();
        }
      }}
      @click=${(ev: Event) => {
        if (ev.target === ev.currentTarget) closeWithRestore();
      }}
    >
      <div class="ha-ui-modal gpu-layer">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:12px">
          <h3 style="margin:0;font-size:1.05rem;font-weight:700">${opts.title}</h3>
          <button type="button" class="ha-icon-btn" aria-label="Close" @click=${closeWithRestore}>✕</button>
        </div>
        <div>${opts.body}</div>
        ${opts.footer ? html`<div style="margin-top:14px;display:flex;justify-content:flex-end;gap:8px">${opts.footer}</div>` : nothing}
      </div>
    </div>
  `;
}

export interface InfoPopoverOptions {
  id: string;
  label: string;
  content: string;
  open: boolean;
  onToggle: (nextOpen: boolean) => void;
}

/** Render a declarative WCAG-compliant info tooltip/popover button (zero imperative DOM hacks). */
export function renderInfoPopover(opts: InfoPopoverOptions): TemplateResult {
  const tipId = `info-tip-${opts.id}`;
  const onKey = (ev: KeyboardEvent) => { if (ev.key === "Escape" && opts.open) { ev.stopPropagation(); opts.onToggle(false); } };
  const onClick = (ev: Event) => { ev.stopPropagation(); opts.onToggle(!opts.open); };
  return html`
    <span style="position:relative;display:inline-flex;align-items:center;" @keydown=${onKey}>
      <button type="button" class="ha-ui-btn" style="width:24px;height:24px;min-width:24px;padding:0;border-radius:999px;font-size:0.75rem;line-height:1;"
        aria-label=${opts.label} aria-expanded=${opts.open ? "true" : "false"} aria-controls=${tipId} @click=${onClick}>i</button>
      ${opts.open ? html`<div id=${tipId} role="tooltip" style="position:absolute;z-index:40;top:calc(100% + 6px);right:0;min-width:200px;max-width:280px;padding:8px 10px;border-radius:10px;background:var(--faserf-surface-elevated, var(--faserf-surface));border:1px solid var(--faserf-border);box-shadow:var(--faserf-shadow-2, 0 8px 24px rgba(0,0,0,.28));color:var(--faserf-text);font-size:0.76rem;line-height:1.4;font-weight:400;">${opts.content}</div>` : nothing}
    </span>
  `;
}

export function renderNonLinearLoader(
  variant: "dual-ring" | "dots" = "dual-ring",
  label = "Loading…"
): TemplateResult {
  if (variant === "dots") {
    return html`
      <span class="ha-nl-dots" role="status" aria-label=${label}>
        <span class="ha-nl-dot"></span>
        <span class="ha-nl-dot" style="animation-delay:-0.16s"></span>
        <span class="ha-nl-dot" style="animation-delay:-0.32s"></span>
      </span>
    `;
  }
  return html`<span class="ha-nl-spinner" role="status" aria-label=${label}></span>`;
}

export function renderCopyableValue(value: string, label?: string): TemplateResult {
  const onCopy = (ev: Event) => {
    ev.stopPropagation();
    void globalThis.navigator?.clipboard?.writeText(value).catch(() => undefined);
  };
  return html`
    <button
      type="button"
      class="ha-ui-btn"
      style="padding:3px 8px;font-family:var(--faserf-font-mono, monospace);font-size:0.78rem"
      title="Copy to clipboard"
      aria-label=${label ?? `Copy ${value}`}
      @click=${onCopy}
    >
      ${value}
    </button>
  `;
}

export function renderKeyboardShortcutsModal(
  open: boolean,
  onClose: () => void,
  shortcuts: ReadonlyArray<{ keys: string; description: string }>
): TemplateResult | typeof nothing {
  return renderGlassModal({
    open,
    title: "Keyboard Shortcuts",
    onClose,
    body: html`
      <div style="display:flex;flex-direction:column;gap:8px">
        ${shortcuts.map(
          (item) => html`
            <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;padding:6px 0;border-bottom:1px solid var(--ha-ui-glass-border)">
              <span style="font-size:0.86rem">${item.description}</span>
              <kbd style="padding:2px 7px;border-radius:6px;border:1px solid var(--ha-ui-glass-border);font-family:var(--faserf-font-mono, monospace);font-size:0.75rem">${item.keys}</kbd>
            </div>
          `
        )}
      </div>
    `,
  });
}
