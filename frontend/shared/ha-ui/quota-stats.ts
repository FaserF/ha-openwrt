import { css, html, nothing, type TemplateResult } from "lit";

export const haQuotaStatsStyles = css`
  .ha-quota-buckets {
    display: flex;
    flex-direction: column;
    gap: 8px;
    margin-top: 10px;
  }
  .ha-quota-bucket {
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  .ha-quota-bucket-head {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
    font-size: 0.76rem;
    color: var(--muted);
  }
  .ha-quota-bucket-head strong {
    color: var(--primary-text-color);
    font-variant-numeric: tabular-nums;
  }
  .ha-quota-bar-track {
    height: 7px;
    border-radius: 999px;
    background: var(--surface-2, rgba(255, 255, 255, 0.08));
    overflow: hidden;
  }
  .ha-quota-bar-fill {
    height: 100%;
    border-radius: 999px;
    background: var(--accent);
    transition: width 300ms var(--ha-ui-spring, ease);
  }
  .ha-quota-bar-fill.warn {
    background: var(--warn, #f59e0b);
  }
  .ha-quota-bar-fill.neg {
    background: var(--neg, #ef4444);
  }
  .ha-breakdown-list {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .ha-breakdown-row {
    display: flex;
    flex-direction: column;
    gap: 3px;
  }
  .ha-breakdown-head {
    display: flex;
    justify-content: space-between;
    gap: 8px;
    font-size: 0.78rem;
  }
  .ha-breakdown-label {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .ha-breakdown-value {
    color: var(--muted);
    flex-shrink: 0;
    font-variant-numeric: tabular-nums;
  }
  .ha-spark-bars {
    display: flex;
    align-items: flex-end;
    gap: 4px;
    height: 54px;
    padding-top: 4px;
  }
  .ha-spark-col {
    flex: 1 1 0;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: flex-end;
    height: 100%;
    min-width: 0;
  }
  .ha-spark-bar {
    width: 100%;
    min-height: 2px;
    border-radius: 4px 4px 0 0;
    background: color-mix(in srgb, var(--accent) 80%, transparent);
    transition: height 240ms ease;
  }
  .ha-spark-lbl {
    font-size: 0.62rem;
    color: var(--muted);
    margin-top: 2px;
    white-space: nowrap;
  }
`;

export interface QuotaBucketItem {
  label: string;
  pct: number | null | undefined;
  resetText?: string;
  exhausted?: boolean;
  blocked?: boolean;
}

/** Render independent quota buckets (e.g. 5h, 7d, Claude) without collapsing them. */
export function renderDualQuotaBars(buckets: ReadonlyArray<QuotaBucketItem>): TemplateResult {
  const visible = buckets.filter((b) => b.pct !== undefined || b.exhausted || b.blocked);
  if (!visible.length) return html``;
  return html`
    <div class="ha-quota-buckets">
      ${visible.map((b) => {
        const hasPct = b.pct !== null && b.pct !== undefined;
        const pct = b.blocked || b.exhausted ? 0 : hasPct ? Math.max(0, Math.min(100, Number(b.pct))) : 0;
        const fillCls = b.blocked || b.exhausted || (hasPct && pct < 15) ? "neg" : hasPct && pct < 40 ? "warn" : "";
        const valueLabel = b.blocked || b.exhausted ? "0%" : hasPct ? `${pct.toFixed(0)}%` : "—";
        return html`
          <div class="ha-quota-bucket">
            <div class="ha-quota-bucket-head">
              <span>${b.label}</span>
              <span style="display:inline-flex;align-items:center;gap:8px">
                ${b.resetText ? html`<span>${b.resetText}</span>` : nothing}
                <strong>${valueLabel}</strong>
              </span>
            </div>
            <div class="ha-quota-bar-track" aria-label="${b.label} remaining ${valueLabel}">
              <div class="ha-quota-bar-fill ${fillCls}" style="width:${hasPct || b.exhausted || b.blocked ? pct : 0}%"></div>
            </div>
          </div>
        `;
      })}
    </div>
  `;
}

export interface StatBreakdownItem {
  label: string;
  value: number;
  valueText?: string;
}

/** Render horizontal proportional bar list (top models, top projects, categories). */
export function renderStatBreakdownList(
  items: ReadonlyArray<StatBreakdownItem>,
  emptyText = "No data yet.",
): TemplateResult {
  if (!items.length) {
    return html`<div style="font-size:0.8rem;color:var(--muted)">${emptyText}</div>`;
  }
  const maxVal = Math.max(1, ...items.map((i) => i.value));
  return html`
    <div class="ha-breakdown-list">
      ${items.map((item) => {
        const w = Math.max(2, Math.round((item.value / maxVal) * 100));
        return html`
          <div class="ha-breakdown-row">
            <div class="ha-breakdown-head">
              <span class="ha-breakdown-label" title=${item.label}>${item.label}</span>
              <span class="ha-breakdown-value">${item.valueText ?? item.value.toLocaleString()}</span>
            </div>
            <div class="ha-quota-bar-track" style="height:6px">
              <div class="ha-quota-bar-fill" style="width:${w}%"></div>
            </div>
          </div>
        `;
      })}
    </div>
  `;
}

export interface ActivitySparkItem {
  label: string;
  value: number;
}

/** Render a compact daily activity vertical sparkline bar chart. */
export function renderActivitySparkBars(items: ReadonlyArray<ActivitySparkItem>): TemplateResult {
  if (!items.length) {
    return html`<div style="font-size:0.8rem;color:var(--muted)">No recent activity recorded.</div>`;
  }
  const maxVal = Math.max(1, ...items.map((i) => i.value));
  return html`
    <div class="ha-spark-bars" role="img" aria-label="Daily activity chart">
      ${items.map((it) => {
        const h = Math.max(it.value > 0 ? 12 : 3, Math.round((it.value / maxVal) * 100));
        return html`
          <div class="ha-spark-col" title="${it.label}: ${it.value}">
            <div class="ha-spark-bar" style="height:${h}%"></div>
            <span class="ha-spark-lbl">${it.label}</span>
          </div>
        `;
      })}
    </div>
  `;
}
