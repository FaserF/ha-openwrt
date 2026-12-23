/**
 * @faserf/ha-ui Lovelace Dashboard Custom Card Base & Registry Helpers (v6.2).
 * Harvested from ha-openwrt, ha-finance-hub, and ha-sentinel dashboard bundles.
 */
import { LitElement, css, type CSSResultGroup } from "lit";
import { property, state } from "lit/decorators.js";
import { applyTheme, getStoredThemeState, resolveTheme, type FaserfEco } from "@faserf/ui-core";
import { haUiTokens } from "./tokens.css";

export interface DashboardHassLike {
  states?: Record<string, { entity_id: string; state: string; attributes?: Record<string, unknown> }>;
  locale?: { language?: string };
  themes?: { darkMode?: boolean };
  callService?: (domain: string, service: string, data?: Record<string, unknown>) => Promise<unknown>;
  callWS?: <T = unknown>(msg: Record<string, unknown>) => Promise<T>;
}

export interface CustomCardMetadata {
  type: string;
  name: string;
  description: string;
  preview?: boolean;
  documentationURL?: string;
}

export interface CustomStrategyMetadata {
  type: string;
  strategyType: "section" | "view" | "dashboard";
  name: string;
}

export interface LovelaceGridOptions {
  columns?: number;
  rows?: number;
  min_columns?: number;
  min_rows?: number;
  max_columns?: number;
}

export function registerFaserfCustomCard(meta: CustomCardMetadata): void {
  if (typeof window === "undefined") return;
  const w = window as unknown as { customCards?: CustomCardMetadata[] };
  w.customCards ??= [];
  if (!w.customCards.some((c) => c.type === meta.type)) {
    w.customCards.push(meta);
  }
}

export function registerFaserfCustomStrategy(meta: CustomStrategyMetadata): void {
  if (typeof window === "undefined") return;
  const w = window as unknown as { customStrategies?: CustomStrategyMetadata[] };
  w.customStrategies ??= [];
  if (!w.customStrategies.some((s) => s.type === meta.type && s.strategyType === meta.strategyType)) {
    w.customStrategies.push(meta);
  }
}

export class HaDashboardCardBase<
  TConfig extends Record<string, unknown> = Record<string, unknown>,
> extends LitElement {
  @property({ attribute: false }) public hass?: DashboardHassLike;
  @state() protected _config: TConfig = {} as TConfig;

  protected eco: FaserfEco = "ha";

  static override styles: CSSResultGroup = [
    haUiTokens,
    css`
      :host {
        display: block;
      }
      ha-card {
        display: block;
        padding: var(--faserf-space-md, 1rem);
        background: var(--ha-card-background, var(--faserf-surface));
        border: 1px solid var(--ha-card-border-color, var(--faserf-border));
        border-radius: var(--ha-card-border-radius, var(--faserf-radius-lg, 18px));
        color: var(--primary-text-color, var(--faserf-text));
      }
      .dc-header {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        margin-bottom: 12px;
      }
      .dc-title {
        margin: 0;
        font-size: var(--faserf-text-base, 1rem);
        font-weight: 700;
      }
      .dc-link {
        color: var(--faserf-accent-text, var(--primary-color));
        text-decoration: none;
        font-size: var(--faserf-text-xs, 0.78rem);
        font-weight: 600;
        min-height: var(--faserf-tap-min, 44px);
        display: inline-flex;
        align-items: center;
      }
      .dc-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(92px, 1fr));
        gap: 8px;
      }
      .dc-tile {
        background: var(--faserf-surface-2, var(--secondary-background-color));
        border: 1px solid var(--faserf-border, var(--divider-color));
        border-radius: var(--faserf-radius-sm, 10px);
        padding: 10px;
        text-align: center;
      }
      .dc-val {
        font-size: var(--faserf-text-lg, 1.125rem);
        font-weight: 700;
        font-variant-numeric: tabular-nums;
        color: var(--faserf-text, var(--primary-text-color));
      }
      .dc-lbl {
        font-size: var(--faserf-text-xs, 0.75rem);
        color: var(--faserf-text-muted, var(--secondary-text-color));
      }
    `,
  ];

  public setConfig(config: TConfig): void {
    this._config = (config ?? {}) as TConfig;
  }

  public getCardSize(): number {
    return 3;
  }

  public getGridOptions(): LovelaceGridOptions {
    return { columns: 12, rows: 3, min_columns: 6, min_rows: 2 };
  }

  protected override updated(changed: Map<PropertyKey, unknown>): void {
    super.updated(changed);
    if (changed.has("hass")) {
      const stored = getStoredThemeState(this);
      const resolved = resolveTheme(stored.theme, this.hass, this);
      applyTheme(stored.theme, stored.oled, { root: this, eco: this.eco, hass: this.hass });
      this.setAttribute("data-faserf-resolved-theme", resolved);
    }
  }

  protected findStateBySuffix(suffixes: ReadonlyArray<string>): string | null {
    const states = this.hass?.states ?? {};
    const key = Object.keys(states).find(
      (id) => id.startsWith("sensor.") && suffixes.some((s) => id.endsWith(s)),
    );
    return key ? states[key].state : null;
  }
}
