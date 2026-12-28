import { css, html, nothing, type TemplateResult } from "lit";
import { fmtRelative, fmtValue } from "@faserf/ui-core";

export interface StandardPanelKpi {
  id: string;
  label: string;
  value: string | number | null | undefined;
  sub?: string;
  tone?: "ok" | "warn" | "err" | "accent" | "neutral";
}

export interface StandardPanelHealthItem {
  id: string;
  label: string;
  status: "ok" | "warn" | "err" | "unknown";
  detail?: string;
  updatedAt?: Date | string | number | null;
}

export interface StandardPanelDiagnosticItem {
  label: string;
  value: string | number | boolean | null | undefined;
}

export interface StandardPanelSectionSlots {
  kpis?: ReadonlyArray<StandardPanelKpi>;
  health?: ReadonlyArray<StandardPanelHealthItem>;
  configContent?: TemplateResult | typeof nothing;
  diagnostics?: ReadonlyArray<StandardPanelDiagnosticItem>;
  aboutContent?: TemplateResult | typeof nothing;
}

export interface StandardPanelOptions extends StandardPanelSectionSlots {
  title: string;
  subtitle?: string;
  version?: string;
  githubRepo?: string;
  activeSection?: "status" | "health" | "config" | "diagnostics" | "about";
  onSectionChange?: (section: "status" | "health" | "config" | "diagnostics" | "about") => void;
  onRefresh?: () => void;
  loading?: boolean;
  error?: string;
  emptyMessage?: string;
}

export const haStandardPanelStyles = css`
  .ha-std-shell {
    display: flex;
    flex-direction: column;
    gap: var(--faserf-space-md, 1rem);
    container-type: inline-size;
  }
  .ha-std-tabs {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    /**
     * 4 primary tabs (General · Appearance · Connections · Advanced) + Cmd+K search
     */
    padding: 4px;
    border-radius: var(--faserf-radius-md, 14px);
    background: var(--faserf-surface-2, var(--surface-2));
    border: 1px solid var(--faserf-border, var(--border));
  }
  .ha-std-tab {
    appearance: none;
    min-height: var(--faserf-tap-min, 44px);
    padding: 0 14px;
    border-radius: var(--faserf-radius-sm, 10px);
    border: 1px solid transparent;
    background: transparent;
    color: var(--faserf-text-muted, var(--muted));
    font: inherit;
    font-size: 0.85rem;
    font-weight: 600;
    cursor: pointer;
  }
  .ha-std-tab[aria-selected="true"] {
    background: var(--faserf-accent, var(--accent));
    color: var(--faserf-on-accent, #ffffff);
  }
  .ha-std-tab:focus-visible,
  .ha-std-refresh:focus-visible {
    outline: 2px solid var(--faserf-focus-ring, Highlight);
    outline-offset: 2px;
  }
  .ha-std-kpi-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
    gap: var(--faserf-space-sm, 0.75rem);
  }
  .ha-std-card {
    padding: var(--faserf-density-pad, 1rem);
    border-radius: var(--faserf-radius-lg, 18px);
    background: var(--faserf-surface, var(--surface));
    border: 1px solid var(--faserf-border, var(--border));
    box-shadow: var(--faserf-shadow-1);
  }
  .ha-std-kpi-label {
    font-size: 0.72rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--faserf-text-muted, var(--muted));
  }
  .ha-std-kpi-value {
    margin-block-start: 4px;
    font-size: clamp(1.25rem, 1rem + 0.8cqi, 1.65rem);
    font-weight: 800;
    font-variant-numeric: tabular-nums;
    letter-spacing: -0.02em;
  }
  .ha-std-kpi-sub {
    margin-block-start: 2px;
    font-size: 0.78rem;
    color: var(--faserf-text-muted, var(--muted));
  }
  .ha-std-list {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .ha-std-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 10px 12px;
    border-radius: var(--faserf-radius-sm, 10px);
    background: var(--faserf-surface-2, var(--surface-2));
    border: 1px solid var(--faserf-border, var(--border));
    font-variant-numeric: tabular-nums;
  }
  .ha-std-refresh {
    appearance: none;
    min-height: var(--faserf-tap-min, 44px);
    padding: 0 14px;
    border-radius: var(--faserf-radius-sm, 10px);
    border: 1px solid var(--faserf-border, var(--border));
    background: var(--faserf-surface-2, var(--surface-2));
    color: var(--faserf-text, var(--primary-text-color));
    font: inherit;
    font-size: 0.82rem;
    font-weight: 600;
    cursor: pointer;
  }
  @container (max-width: 34rem) {
    .ha-std-row {
      flex-direction: column;
      align-items: flex-start;
    }
  }
`;

const SECTIONS: ReadonlyArray<{ id: NonNullable<StandardPanelOptions["activeSection"]>; label: string }> = [
  { id: "status", label: "Status" },
  { id: "health", label: "Live Health" },
  { id: "config", label: "Config" },
  { id: "diagnostics", label: "Diagnostics" },
  { id: "about", label: "About" },
];

/**
 * Reusable Tier-2 HA integration panel preset:
 * Status KPIs + Live Health + Config/Options + Diagnostics + About.
 */
export function renderStandardPanel(opts: StandardPanelOptions): TemplateResult {
  const active = opts.activeSection ?? "status";
  const kpis = opts.kpis ?? [];
  const health = opts.health ?? [];
  const diagnostics = opts.diagnostics ?? [];
  const repoUrl = opts.githubRepo ? `https://github.com/${opts.githubRepo}` : "";

  return html`
    <section class="ha-std-shell" aria-label=${opts.title}>
      <div class="ha-std-row" style="background:transparent;border:none;padding:0;">
        <div>
          <h1 style="margin:0;font-size:clamp(1.25rem,1rem + 0.9vw,1.75rem);">${opts.title}</h1>
          ${opts.subtitle ? html`<p class="ha-std-kpi-sub">${opts.subtitle}</p>` : nothing}
        </div>
        ${opts.onRefresh
          ? html`<button type="button" class="ha-std-refresh" @click=${opts.onRefresh}>Refresh</button>`
          : nothing}
      </div>

      <div class="ha-std-tabs" role="tablist" aria-label="Panel sections">
        ${SECTIONS.map(
          (sec) => html`
            <button
              type="button"
              role="tab"
              class="ha-std-tab"
              aria-selected=${String(active === sec.id)}
              tabindex=${active === sec.id ? 0 : -1}
              @click=${() => opts.onSectionChange?.(sec.id)}
            >
              ${sec.label}
            </button>
          `,
        )}
      </div>

      ${opts.loading
        ? html`<div class="ha-std-card" role="status">Loading panel data...</div>`
        : opts.error
          ? html`<div class="ha-std-card" role="alert"><strong>Unable to load data:</strong> ${opts.error}</div>`
          : active === "status"
            ? kpis.length === 0
              ? html`<div class="ha-std-card" role="status">${opts.emptyMessage ?? "No status metrics available."}</div>`
              : html`
                  <div class="ha-std-kpi-grid">
                    ${kpis.map(
                      (k) => html`
                        <div class="ha-std-card">
                          <div class="ha-std-kpi-label">${k.label}</div>
                          <div class="ha-std-kpi-value">${fmtValue(k.value)}</div>
                          ${k.sub ? html`<div class="ha-std-kpi-sub">${k.sub}</div>` : nothing}
                        </div>
                      `,
                    )}
                  </div>
                `
            : active === "health"
              ? health.length === 0
                ? html`<div class="ha-std-card" role="status">No health checks reported.</div>`
                : html`
                    <div class="ha-std-list">
                      ${health.map(
                        (h) => html`
                          <div class="ha-std-row">
                            <div>
                              <strong>${h.label}</strong>
                              ${h.detail ? html`<div class="ha-std-kpi-sub">${h.detail}</div>` : nothing}
                            </div>
                            <span class="ha-std-kpi-sub">
                              ${h.status.toUpperCase()}${h.updatedAt ? ` · ${fmtRelative(h.updatedAt)}` : ""}
                            </span>
                          </div>
                        `,
                      )}
                    </div>
                  `
              : active === "config"
                ? (opts.configContent ?? html`<div class="ha-std-card" role="status">Use Home Assistant integration options to configure this integration.</div>`)
                : active === "diagnostics"
                  ? diagnostics.length === 0
                    ? html`<div class="ha-std-card" role="status">No diagnostic entries available.</div>`
                    : html`
                        <div class="ha-std-list">
                          ${diagnostics.map(
                            (d) => html`
                              <div class="ha-std-row">
                                <span>${d.label}</span>
                                <strong>${fmtValue(d.value)}</strong>
                              </div>
                            `,
                          )}
                        </div>
                      `
                  : html`
                      <div class="ha-std-card">
                        <h2 style="margin:0 0 6px;">${opts.title}</h2>
                        <p class="ha-std-kpi-sub">
                          ${opts.version ? `Version ${opts.version}` : "Home Assistant Integration"}
                        </p>
                        ${opts.aboutContent ?? nothing}
                        ${repoUrl
                          ? html`<p style="margin-block-start:12px;"><a href=${repoUrl} target="_blank" rel="noopener noreferrer">GitHub Repository ↗</a></p>`
                          : nothing}
                      </div>
                    `}
    </section>
  `;
}
