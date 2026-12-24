import { css, html, nothing, type TemplateResult } from "lit";

/**
 * Shared router/network flyout card helpers & styles promoted from
 * pre-centralization ha-openwrt (f16e0e1) and ha-speedport (6dfe196).
 */

export interface RouterFlyoutMetric {
  label: string;
  value: string;
  tone?: "ok" | "warn" | "err" | "neutral";
}

export interface RouterFlyoutOptions {
  title: string;
  subtitle?: string;
  online?: boolean;
  expanded?: boolean;
  metrics?: readonly RouterFlyoutMetric[];
  onToggle?: () => void;
  onRefresh?: () => void;
  refreshLabel?: string;
}

export const routerFlyoutStyles = css`
  .rf-card {
    background: var(--faserf-surface, var(--ha-card-background));
    border: 1px solid var(--faserf-border, var(--divider-color));
    border-radius: var(--faserf-radius-lg, 16px);
    padding: 0.875rem 1rem;
    color: var(--faserf-text, var(--primary-text-color));
  }
  .rf-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.75rem;
  }
  .rf-title-group {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    min-width: 0;
  }
  .rf-dot {
    width: 10px;
    height: 10px;
    border-radius: 999px;
    flex: 0 0 auto;
    background: var(--faserf-text-subtle);
  }
  .rf-dot.is-online {
    background: var(--faserf-ok);
  }
  .rf-dot.is-offline {
    background: var(--faserf-err);
  }
  .rf-title {
    font-weight: 600;
    font-size: 0.95rem;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .rf-sub {
    font-size: 0.8rem;
    color: var(--faserf-text-muted, var(--secondary-text-color));
  }
  .rf-actions {
    display: flex;
    align-items: center;
    gap: 0.35rem;
  }
  .rf-btn {
    min-width: var(--faserf-tap-min, 44px);
    min-height: var(--faserf-tap-min, 44px);
    padding: 0 0.75rem;
    border-radius: var(--faserf-radius-md, 10px);
    border: 1px solid var(--faserf-border);
    background: var(--faserf-surface-2);
    color: inherit;
    font: inherit;
    font-size: 0.82rem;
    font-weight: 600;
    cursor: pointer;
  }
  .rf-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
    gap: 0.5rem;
    margin-top: 0.75rem;
  }
  .rf-metric {
    background: var(--faserf-surface-2);
    border-radius: var(--faserf-radius-sm, 8px);
    padding: 0.5rem 0.65rem;
  }
  .rf-metric-label {
    font-size: 0.75rem;
    color: var(--faserf-text-muted);
  }
  .rf-metric-val {
    font-size: 0.95rem;
    font-weight: 600;
    font-variant-numeric: tabular-nums;
  }
`;

export function renderRouterFlyoutCard(opts: RouterFlyoutOptions): TemplateResult {
  const statusClass = opts.online === undefined ? "" : opts.online ? "is-online" : "is-offline";
  const metrics = opts.metrics ?? [];
  return html`
    <section class="rf-card" aria-label=${opts.title}>
      <div class="rf-header">
        <div class="rf-title-group">
          <span class="rf-dot ${statusClass}" aria-hidden="true"></span>
          <div>
            <div class="rf-title">${opts.title}</div>
            ${opts.subtitle ? html`<div class="rf-sub">${opts.subtitle}</div>` : nothing}
          </div>
        </div>
        <div class="rf-actions">
          ${opts.onRefresh
            ? html`<button type="button" class="rf-btn" @click=${opts.onRefresh}>
                ${opts.refreshLabel ?? "Refresh"}
              </button>`
            : nothing}
          ${opts.onToggle
            ? html`<button
                type="button"
                class="rf-btn"
                aria-expanded=${String(Boolean(opts.expanded))}
                @click=${opts.onToggle}
              >
                ${opts.expanded ? "Hide" : "Details"}
              </button>`
            : nothing}
        </div>
      </div>
      ${opts.expanded && metrics.length > 0
        ? html`<div class="rf-grid">
            ${metrics.map(
              (m) => html`<div class="rf-metric">
                <div class="rf-metric-label">${m.label}</div>
                <div class="rf-metric-val">${m.value}</div>
              </div>`,
            )}
          </div>`
        : nothing}
    </section>
  `;
}
