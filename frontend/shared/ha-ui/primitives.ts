import { css, html, nothing, type TemplateResult } from "lit";

export type HaStatusTone = "pos" | "neg" | "warn" | "accent" | "neutral";

/**
 * Shared glassmorphic cards, pills, hero surfaces, modals, and skeleton loaders.
 */
export const haUiPrimitiveStyles = css`
  .ha-glass-card,
  .ha-ui-card {
    background: var(--ha-ui-glass-bg);
    border: 1px solid var(--ha-ui-glass-border);
    border-radius: var(--card-radius, 14px);
    box-shadow: var(--ha-ui-glass-highlight), var(--ha-card-box-shadow, 0 4px 18px rgba(0, 0, 0, 0.08));
    backdrop-filter: var(--ha-ui-glass-blur);
    -webkit-backdrop-filter: var(--ha-ui-glass-blur);
    padding: 16px;
    margin-bottom: 12px;
    contain: layout style;
    transition:
      transform var(--ha-ui-spring-fast),
      border-color 160ms ease,
      box-shadow 180ms ease;
  }

  .ha-glass-card.interactive:hover,
  .ha-ui-card.interactive:hover {
    border-color: color-mix(in srgb, var(--accent) 44%, var(--ha-ui-glass-border));
    box-shadow: var(--ha-ui-glass-highlight), var(--ha-ui-shadow-float);
    transform: translate3d(0, -2px, 0);
  }

  .ha-glass-card.interactive:active,
  .ha-ui-card.interactive:active {
    transform: translate3d(0, 0, 0) scale(0.985);
  }

  .ha-hero-card {
    position: relative;
    overflow: hidden;
    background:
      radial-gradient(
        120% 90% at 10% 0%,
        color-mix(in srgb, var(--accent) 16%, transparent) 0%,
        transparent 60%
      ),
      var(--ha-ui-glass-elevated);
    border: 1px solid color-mix(in srgb, var(--accent) 24%, var(--ha-ui-glass-border));
    border-radius: calc(var(--card-radius, 14px) + 2px);
    box-shadow: var(--ha-ui-glass-highlight), var(--ha-ui-shadow-soft);
    backdrop-filter: var(--ha-ui-glass-blur);
    -webkit-backdrop-filter: var(--ha-ui-glass-blur);
    padding: 18px 20px;
    margin-bottom: 14px;
  }

  .ha-hero-eyebrow {
    font-size: 0.74rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--muted);
  }

  .ha-hero-value {
    font-size: clamp(1.7rem, 3.6vw, 2.35rem);
    font-weight: 800;
    letter-spacing: -0.03em;
    margin: 4px 0 6px;
    line-height: 1.1;
  }

  .ha-hero-sub {
    font-size: 0.84rem;
    color: var(--muted);
  }

  .ha-ui-pill {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    font-size: 0.75rem;
    font-weight: 600;
    padding: 3px 10px;
    border-radius: 999px;
    background: var(--surface-2);
    color: var(--primary-text-color);
    border: 1px solid transparent;
    white-space: nowrap;
  }

  .ha-ui-pill.pos {
    background: rgba(16, 185, 129, 0.14);
    border-color: rgba(16, 185, 129, 0.25);
    color: var(--pos);
  }

  .ha-ui-pill.neg {
    background: rgba(239, 68, 68, 0.14);
    border-color: rgba(239, 68, 68, 0.25);
    color: var(--neg);
  }

  .ha-ui-pill.warn {
    background: rgba(245, 158, 11, 0.14);
    border-color: rgba(245, 158, 11, 0.25);
    color: var(--warn);
  }

  .ha-ui-pill.accent {
    background: color-mix(in srgb, var(--accent) 16%, transparent);
    border-color: color-mix(in srgb, var(--accent) 30%, transparent);
    color: color-mix(in srgb, var(--accent) 82%, var(--primary-text-color));
  }

  .ha-ui-btn {
    border: 1px solid var(--ha-ui-glass-border);
    border-radius: 10px;
    padding: 8px 14px;
    cursor: pointer;
    font: inherit;
    font-size: 0.84rem;
    font-weight: 600;
    background: var(--surface);
    color: var(--primary-text-color);
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    transition:
      transform 120ms var(--ha-ui-spring),
      border-color 160ms ease,
      background-color 160ms ease;
  }

  .ha-ui-btn:hover:not(:disabled) {
    border-color: var(--accent);
  }

  .ha-ui-btn:active:not(:disabled) {
    transform: scale(0.97);
  }

  .ha-ui-btn:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }

  .ha-ui-btn.primary {
    background: var(--accent);
    color: var(--accent-fg, #ffffff);
    border-color: transparent;
  }

  .ha-ui-modal-backdrop {
    position: fixed;
    inset: 0;
    z-index: 60;
    display: grid;
    place-items: center;
    padding: 16px;
    background: rgba(0, 0, 0, 0.56);
    backdrop-filter: blur(8px);
    -webkit-backdrop-filter: blur(8px);
  }

  .ha-ui-modal {
    width: min(560px, 100%);
    max-height: 86vh;
    overflow-y: auto;
    border-radius: 16px;
    background: var(--ha-ui-glass-elevated);
    border: 1px solid var(--ha-ui-glass-border);
    box-shadow: var(--ha-ui-glass-highlight), var(--ha-ui-shadow-float);
    backdrop-filter: var(--ha-ui-glass-blur);
    -webkit-backdrop-filter: var(--ha-ui-glass-blur);
    padding: 18px 20px;
    animation: ha-modal-in 240ms var(--ha-ui-spring) both;
  }

  .ha-ui-empty {
    text-align: center;
    padding: 28px 16px;
    color: var(--muted);
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 8px;
  }

  .ha-ui-empty-title {
    font-size: 0.96rem;
    font-weight: 600;
    color: var(--primary-text-color);
  }

  .ha-ui-skeleton {
    position: relative;
    overflow: hidden;
    border-radius: 12px;
    background: var(--surface-2);
    contain: strict;
  }

  .ha-ui-skeleton::after {
    content: "";
    position: absolute;
    inset: 0;
    background: linear-gradient(
      90deg,
      transparent 0%,
      color-mix(in srgb, var(--muted) 16%, transparent) 50%,
      transparent 100%
    );
    animation: ha-shimmer-gpu 1.35s var(--ha-ui-spring) infinite;
    will-change: transform;
  }

  @keyframes ha-shimmer-gpu {
    from {
      transform: translate3d(-100%, 0, 0);
    }
    to {
      transform: translate3d(100%, 0, 0);
    }
  }
`;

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

/** Render an accessible glassmorphic modal dialog. */
export function renderGlassModal(opts: GlassModalOptions): TemplateResult | typeof nothing {
  if (!opts.open) return nothing;
  return html`
    <div
      class="ha-ui-modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label=${opts.title}
      @click=${(ev: Event) => {
        if (ev.target === ev.currentTarget) opts.onClose();
      }}
    >
      <div class="ha-ui-modal gpu-layer">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:12px">
          <h3 style="margin:0;font-size:1.05rem;font-weight:700">${opts.title}</h3>
          <button class="ha-icon-btn" aria-label="Close" @click=${opts.onClose}>✕</button>
        </div>
        <div>${opts.body}</div>
        ${opts.footer ? html`<div style="margin-top:14px;display:flex;justify-content:flex-end;gap:8px">${opts.footer}</div>` : nothing}
      </div>
    </div>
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
