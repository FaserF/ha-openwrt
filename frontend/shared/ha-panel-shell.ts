import { css, html, nothing, type TemplateResult } from "lit";
import {
  FASERF_THEMES,
  type FaserfThemeId,
  getStoredFaserfTheme,
  setStoredFaserfTheme,
} from "./ha-ui/tokens.css";

/**
 * Shared Adaptive Home Assistant PWA Shell styles.
 * Mobile (<960px): Sticky 56px glass topbar + Revera floating thumb dock.
 * Desktop (>=960px): Auto-morphs into a sleek glass left navigation rail.
 */
export const haPanelShellStyles = css`
  :host {
    display: block;
    min-height: 100vh;
    background: var(--ha-panel-background, var(--primary-background-color, #111827));
    color: var(--primary-text-color, #f3f4f6);
    font-family: var(--paper-font-body1_-_font-family, Roboto, system-ui, -apple-system, sans-serif);
    -webkit-font-smoothing: antialiased;
    --accent: var(--primary-color, #03a9f4);
    --accent-fg: var(--text-primary-color, #ffffff);
    --surface: var(--ha-card-background, var(--card-background-color, #1c1c1c));
    --surface-2: var(--secondary-background-color, rgba(127, 127, 127, 0.08));
    --border: var(--divider-color, rgba(127, 127, 127, 0.22));
    --muted: var(--secondary-text-color, #9ca3af);
    --pos: var(--success-color, #10b981);
    --neg: var(--error-color, #ef4444);
    --warn: var(--warning-color, #f59e0b);
    --card-radius: var(--ha-card-border-radius, 14px);
    --ha-rail-width: 224px;
  }

  * {
    box-sizing: border-box;
  }

  .ha-topbar {
    position: sticky;
    top: 0;
    z-index: 30;
    height: calc(56px + env(safe-area-inset-top, 0px));
    padding: env(safe-area-inset-top, 0px) 10px 0 8px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    background: var(--ha-panel-toolbar-background, var(--ha-ui-glass-elevated, var(--surface)));
    color: var(--app-header-text-color, var(--primary-text-color));
    border-bottom: 1px solid var(--ha-ui-glass-border, var(--border));
    backdrop-filter: var(--ha-ui-glass-blur, blur(24px) saturate(165%));
    -webkit-backdrop-filter: var(--ha-ui-glass-blur, blur(24px) saturate(165%));
  }

  .ha-topbar-left,
  .ha-topbar-right {
    display: flex;
    align-items: center;
    gap: 4px;
    min-width: 0;
  }

  .ha-mobile-more-wrap {
    display: inline-flex;
    position: relative;
  }

  .ha-desktop-action {
    display: none !important;
  }

  @media (min-width: 520px) {
    .ha-mobile-more-wrap {
      display: none !important;
    }
    .ha-desktop-action {
      display: inline-flex !important;
    }
  }

  .ha-overflow-menu {
    position: absolute;
    top: 46px;
    right: 0;
    z-index: 60;
    min-width: 196px;
    background: var(--ha-ui-glass-elevated, var(--surface));
    border: 1px solid var(--ha-ui-glass-border, var(--border));
    border-radius: 14px;
    box-shadow: var(--ha-ui-shadow-float, 0 10px 28px rgba(0, 0, 0, 0.28));
    backdrop-filter: var(--ha-ui-glass-blur, blur(24px) saturate(165%));
    -webkit-backdrop-filter: var(--ha-ui-glass-blur, blur(24px) saturate(165%));
    padding: 6px;
    display: flex;
    flex-direction: column;
    gap: 2px;
  }

  .ha-overflow-item {
    border: none;
    background: transparent;
    color: var(--primary-text-color);
    font: inherit;
    font-size: 0.84rem;
    padding: 9px 10px;
    border-radius: 9px;
    text-align: left;
    cursor: pointer;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }

  .ha-overflow-item:hover {
    background: var(--surface-2);
  }

  .ha-topbar-title-wrap {
    display: flex;
    align-items: center;
    gap: 8px;
    min-width: 0;
    margin-left: 2px;
  }

  .ha-topbar-icon {
    width: 30px;
    height: 30px;
    border-radius: 9px;
    display: grid;
    place-items: center;
    flex-shrink: 0;
    background: color-mix(in srgb, var(--accent) 16%, transparent);
    color: var(--accent);
  }

  .ha-topbar-title {
    margin: 0;
    font-size: 1.04rem;
    font-weight: 700;
    letter-spacing: -0.015em;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .ha-icon-btn {
    position: relative;
    width: 40px;
    height: 40px;
    padding: 0;
    border: none;
    border-radius: 50%;
    background: transparent;
    color: var(--app-header-text-color, var(--primary-text-color));
    display: inline-flex;
    align-items: center;
    justify-content: center;
    cursor: pointer;
    flex-shrink: 0;
    transition: background 0.15s ease, transform 0.14s ease;
  }

  .ha-icon-btn:hover:not(:disabled) {
    background: var(--surface-2);
  }

  .ha-icon-btn:active:not(:disabled) {
    transform: scale(0.94);
  }

  .ha-icon-btn.active {
    color: var(--accent);
    background: color-mix(in srgb, var(--accent) 14%, transparent);
  }

  .ha-icon-btn:disabled {
    opacity: 0.45;
    cursor: not-allowed;
  }

  .ha-badge-dot {
    position: absolute;
    top: 7px;
    right: 7px;
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--accent);
    border: 2px solid var(--app-header-background-color, var(--surface));
  }

  @keyframes ha-spin {
    to {
      transform: rotate(360deg);
    }
  }

  .ha-spin {
    animation: ha-spin 0.9s linear infinite;
  }

  /* Mobile (<960px): Revera-Style Floating Thumb Dock */
  .ha-dock {
    position: fixed;
    left: max(12px, env(safe-area-inset-left, 0px));
    right: max(12px, env(safe-area-inset-right, 0px));
    bottom: calc(12px + env(safe-area-inset-bottom, 0px));
    z-index: 35;
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 10px;
    pointer-events: none;
  }

  .ha-nav-strip {
    pointer-events: auto;
    flex: 1 1 auto;
    max-width: 480px;
    display: flex;
    align-items: stretch;
    justify-content: space-around;
    gap: 4px;
    padding: 5px;
    border-radius: 999px;
    background: var(--ha-ui-glass-elevated, var(--surface));
    border: 1px solid var(--ha-ui-glass-border, var(--border));
    box-shadow: var(--ha-ui-glass-highlight), var(--ha-ui-shadow-float, 0 12px 32px rgba(0, 0, 0, 0.28));
    backdrop-filter: var(--ha-ui-glass-blur, blur(28px) saturate(180%));
    -webkit-backdrop-filter: var(--ha-ui-glass-blur, blur(28px) saturate(180%));
  }

  .ha-dock-action {
    pointer-events: auto;
    width: 54px;
    height: 54px;
    border-radius: 50%;
    flex-shrink: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    border: 1px solid var(--ha-ui-glass-border, var(--border));
    background: var(--ha-ui-glass-elevated, var(--surface));
    color: var(--primary-text-color);
    font: inherit;
    box-shadow: var(--ha-ui-glass-highlight), var(--ha-ui-shadow-float, 0 12px 32px rgba(0, 0, 0, 0.28));
    backdrop-filter: var(--ha-ui-glass-blur, blur(28px) saturate(180%));
    -webkit-backdrop-filter: var(--ha-ui-glass-blur, blur(28px) saturate(180%));
    cursor: pointer;
    transition: transform var(--ha-ui-spring-fast, 200ms ease), color 160ms ease, border-color 160ms ease;
  }

  .ha-dock-action-label {
    display: none;
    font-size: 0.84rem;
    font-weight: 600;
  }

  .ha-dock-action:hover {
    border-color: var(--accent);
  }

  .ha-dock-action:active {
    transform: scale(0.94);
  }

  .ha-dock-action.active {
    color: var(--accent);
    border-color: color-mix(in srgb, var(--accent) 45%, var(--ha-ui-glass-border));
    background: color-mix(in srgb, var(--accent) 16%, var(--ha-ui-glass-elevated));
  }

  .ha-nav-strip button {
    position: relative;
    flex: 1 1 0;
    min-width: 0;
    border: none;
    border-radius: 999px;
    padding: 7px 8px;
    background: transparent;
    color: var(--muted);
    font: inherit;
    font-size: 0.69rem;
    font-weight: 600;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 2px;
    cursor: pointer;
    transition: background 180ms ease, color 180ms ease, transform 140ms ease;
  }

  .ha-nav-strip button .ha-nav-label {
    max-width: 100%;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .ha-nav-badge {
    font-size: 0.66rem;
    font-weight: 700;
    padding: 1px 6px;
    border-radius: 999px;
    background: color-mix(in srgb, var(--accent) 18%, transparent);
    color: var(--accent);
    display: none;
  }

  .ha-nav-strip button:hover {
    color: var(--primary-text-color);
    background: var(--surface-2);
  }

  .ha-nav-strip button.active {
    background: color-mix(in srgb, var(--accent) 14%, transparent);
    color: var(--accent);
  }

  .ha-content {
    max-width: 1280px;
    margin: 0 auto;
    padding: 14px max(12px, env(safe-area-inset-right, 0px)) calc(84px + env(safe-area-inset-bottom, 0px)) max(12px, env(safe-area-inset-left, 0px));
  }

  .ha-kpi-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 10px;
    margin-bottom: 12px;
  }

  .ha-desktop-only {
    display: none;
  }

  .ha-mobile-only {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }

  .ha-mobile-row {
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 10px 12px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
  }

  @keyframes ha-shimmer {
    0% {
      background-position: -200% 0;
    }
    100% {
      background-position: 200% 0;
    }
  }

  .ha-skeleton {
    border-radius: 10px;
    background: linear-gradient(
      90deg,
      var(--surface-2) 25%,
      color-mix(in srgb, var(--muted) 18%, transparent) 50%,
      var(--surface-2) 75%
    );
    background-size: 200% 100%;
    animation: ha-shimmer 1.3s ease-in-out infinite;
  }

  .ha-toast {
    position: fixed;
    left: 12px;
    right: 12px;
    bottom: calc(76px + env(safe-area-inset-bottom, 0px));
    z-index: 45;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    padding: 10px 14px;
    border-radius: 12px;
    background: var(--ha-ui-glass-elevated, var(--surface));
    color: var(--primary-text-color);
    border: 1px solid var(--ha-ui-glass-border, var(--border));
    border-left: 4px solid var(--accent);
    backdrop-filter: var(--ha-ui-glass-blur, blur(20px));
    -webkit-backdrop-filter: var(--ha-ui-glass-blur, blur(20px));
    box-shadow: var(--ha-ui-shadow-float, 0 6px 20px rgba(0, 0, 0, 0.22));
    font-size: 0.85rem;
  }

  .ha-toast.ok {
    border-left-color: var(--pos);
  }

  .ha-toast.err {
    border-left-color: var(--neg);
  }

  .ha-theme-pills {
    display: inline-flex;
    gap: 4px;
    padding: 3px;
    border-radius: 999px;
    background: var(--surface-2);
    border: 1px solid var(--ha-ui-glass-border, var(--border));
  }
  .ha-theme-pill {
    border: none;
    background: transparent;
    color: var(--muted);
    font: inherit;
    font-size: 0.72rem;
    font-weight: 600;
    padding: 4px 9px;
    border-radius: 999px;
    cursor: pointer;
  }
  .ha-theme-pill.active {
    background: var(--accent);
    color: var(--accent-fg, #fff);
  }

  @media (min-width: 640px) {
    .ha-kpi-grid {
      grid-template-columns: repeat(auto-fit, minmax(185px, 1fr));
      gap: 12px;
    }
    .ha-desktop-only {
      display: block;
    }
    .ha-mobile-only {
      display: none;
    }
    .ha-toast {
      left: auto;
      right: 20px;
      bottom: 20px;
      max-width: 420px;
    }
  }

  /* Desktop (>=960px): Adaptive Glass Left Navigation Rail */
  @media (min-width: 960px) {
    .ha-topbar {
      padding-left: calc(var(--ha-rail-width) + 16px);
      padding-right: 18px;
    }
    .ha-dock {
      top: 0;
      bottom: 0;
      left: 0;
      right: auto;
      width: var(--ha-rail-width);
      flex-direction: column;
      justify-content: space-between;
      align-items: stretch;
      padding: 14px 10px 16px;
      background: var(--ha-ui-glass-elevated, var(--surface));
      border-right: 1px solid var(--ha-ui-glass-border, var(--border));
      backdrop-filter: var(--ha-ui-glass-blur, blur(28px) saturate(180%));
      -webkit-backdrop-filter: var(--ha-ui-glass-blur, blur(28px) saturate(180%));
      pointer-events: auto;
      gap: 12px;
    }
    .ha-nav-strip {
      max-width: none;
      flex-direction: column;
      justify-content: flex-start;
      gap: 4px;
      padding: 0;
      border-radius: 0;
      background: transparent;
      border: none;
      box-shadow: none;
      backdrop-filter: none;
      -webkit-backdrop-filter: none;
    }
    .ha-nav-strip button {
      flex: 0 0 auto;
      flex-direction: row;
      justify-content: flex-start;
      gap: 10px;
      border-radius: 12px;
      padding: 10px 12px;
      font-size: 0.84rem;
    }
    .ha-nav-badge {
      display: inline-block;
      margin-left: auto;
    }
    .ha-dock-action {
      width: 100%;
      height: auto;
      border-radius: 12px;
      padding: 10px 12px;
      justify-content: flex-start;
      box-shadow: none;
      background: var(--surface-2);
    }
    .ha-dock-action-label {
      display: inline;
    }
    .ha-content {
      max-width: none;
      margin-left: var(--ha-rail-width);
      padding: 20px 24px 36px;
    }
  }
`;

/** Open or close the Home Assistant sidebar from inside an iframe or custom panel. */
export function toggleHaSidebar(host: HTMLElement): void {
  host.dispatchEvent(new CustomEvent("hass-toggle-menu", { bubbles: true, composed: true }));
  try {
    const parentDoc = window.parent?.document;
    const ha = parentDoc?.querySelector("home-assistant");
    ha?.dispatchEvent(new CustomEvent("hass-toggle-menu", { bubbles: true, composed: true }));
  } catch {
    // Cross-origin or sandboxed iframe fallback
  }
}

/** Return to the previous Home Assistant view (or root dashboard on mobile/Ingress). */
export function navigateBackToHa(): void {
  try {
    if (window.parent && window.parent !== window) {
      if (window.parent.history.length > 1) {
        window.parent.history.back();
        return;
      }
      window.parent.location.assign("/");
      return;
    }
  } catch {
    // Cross-origin fallback
  }
  if (window.history.length > 1) {
    window.history.back();
  } else {
    window.location.assign("/");
  }
}

/** Apply stored per-device theme attribute on host element. */
export function syncHostFaserfTheme(host: HTMLElement): FaserfThemeId {
  const theme = getStoredFaserfTheme();
  host.setAttribute("data-faserf-theme", theme);
  return theme;
}

/** Render compact per-device theme switcher pills (Glass / OLED / Minimal). */
export function renderThemeSwitcher(
  host: HTMLElement,
  onChange?: (theme: FaserfThemeId) => void,
): TemplateResult {
  const current = getStoredFaserfTheme();
  return html`
    <div class="ha-theme-pills" role="group" aria-label="Theme preset">
      ${FASERF_THEMES.map(
        (t) => html`
          <button
            class="ha-theme-pill ${current === t.id ? "active" : ""}"
            @click=${() => {
              setStoredFaserfTheme(t.id, host);
              onChange?.(t.id);
              (host as HTMLElement & { requestUpdate?: () => void }).requestUpdate?.();
            }}
          >
            ${t.label}
          </button>
        `,
      )}
    </div>
  `;
}

export interface HaTopBarOptions {
  host: HTMLElement;
  title: string;
  icon: TemplateResult;
  actions?: TemplateResult;
  showSidebarToggle?: boolean;
  showBack?: boolean;
  onBack?: () => void;
}

/** Render a compact 56px HA-native sticky top app bar with sidebar & back navigation. */
export function renderHaTopBar(opts: HaTopBarOptions): TemplateResult {
  if (!opts.host.hasAttribute("data-faserf-theme")) {
    syncHostFaserfTheme(opts.host);
  }
  const showMenu = opts.showSidebarToggle ?? true;
  const showBack = opts.showBack ?? true;
  return html`
    <header class="ha-topbar">
      <div class="ha-topbar-left">
        ${showMenu
          ? html`
              <button
                class="ha-icon-btn"
                title="Toggle Home Assistant sidebar"
                aria-label="Toggle Home Assistant sidebar"
                @click=${() => toggleHaSidebar(opts.host)}
              >
                <svg width="22" height="22" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                  <path d="M3 6h18v2H3V6zm0 5h18v2H3v-2zm0 5h18v2H3v-2z" />
                </svg>
              </button>
            `
          : nothing}
        ${showBack
          ? html`
              <button
                class="ha-icon-btn"
                title="Back to Home Assistant"
                aria-label="Back to Home Assistant"
                @click=${() => (opts.onBack ? opts.onBack() : navigateBackToHa())}
              >
                <svg width="21" height="21" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                  <path d="M20 11H7.83l5.59-5.59L12 4l-8 8 8 8 1.41-1.41L7.83 13H20v-2z" />
                </svg>
              </button>
            `
          : nothing}
        <div class="ha-topbar-title-wrap">
          <div class="ha-topbar-icon" aria-hidden="true">${opts.icon}</div>
          <h1 class="ha-topbar-title">${opts.title}</h1>
        </div>
      </div>
      <div class="ha-topbar-right">${opts.actions ?? nothing}</div>
    </header>
  `;
}

export interface HaNavItem<T extends string = string> {
  id: T;
  label: string;
  shortLabel?: string;
  icon?: TemplateResult;
  badge?: string | number;
}

export interface HaDockOptions {
  active?: boolean;
  label?: string;
  icon?: TemplateResult;
  onClick: () => void;
}

/** Render Adaptive Navigation: Revera floating bottom dock on mobile, glass left rail on desktop. */
export function renderHaNav<T extends string>(
  items: ReadonlyArray<HaNavItem<T>>,
  activeId: T,
  onSelect: (id: T) => void,
  ariaLabel = "Panel sections",
  dockAction?: HaDockOptions,
): TemplateResult {
  const defaultSettingsIcon = html`
    <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
      <path d="M19.14 12.94c.04-.31.06-.63.06-.94 0-.31-.02-.63-.06-.94l2.03-1.58a.49.49 0 0 0 .12-.61l-1.92-3.32a.49.49 0 0 0-.59-.22l-2.39.96c-.5-.38-1.03-.7-1.62-.94l-.36-2.54a.484.484 0 0 0-.48-.41h-3.84c-.24 0-.43.17-.47.41l-.36 2.54c-.59.24-1.13.57-1.62.94l-2.39-.96a.49.49 0 0 0-.59.22L2.74 8.87c-.12.21-.08.47.12.61l2.03 1.58c-.04.31-.06.63-.06.94s.02.63.06.94l-2.03 1.58a.49.49 0 0 0-.12.61l1.92 3.32c.12.22.37.29.59.22l2.39-.96c.5.38 1.03.7 1.62.94l.36 2.54c.05.24.24.41.48.41h3.84c.24 0 .44-.17.47-.41l.36-2.54c.59-.24 1.13-.56 1.62-.94l2.39.96c.22.08.47 0 .59-.22l1.92-3.32c.12-.22.07-.47-.12-.61l-2.01-1.58zM12 15.6A3.6 3.6 0 1 1 12 8.4a3.6 3.6 0 0 1 0 7.2z"/>
    </svg>
  `;
  return html`
    <div class="ha-dock">
      <nav class="ha-nav-strip" aria-label=${ariaLabel}>
        ${items.map(
          (item) => html`
            <button
              class=${activeId === item.id ? "active" : ""}
              aria-current=${activeId === item.id ? "page" : "false"}
              @click=${() => onSelect(item.id)}
            >
              ${item.icon ?? nothing}
              <span class="ha-nav-label">${item.shortLabel ?? item.label}</span>
              ${item.badge !== undefined ? html`<span class="ha-nav-badge">${item.badge}</span>` : nothing}
            </button>
          `,
        )}
      </nav>
      ${dockAction
        ? html`
            <button
              class="ha-dock-action ${dockAction.active ? "active" : ""}"
              title=${dockAction.label ?? "Settings & About"}
              aria-label=${dockAction.label ?? "Settings & About"}
              @click=${dockAction.onClick}
            >
              ${dockAction.icon ?? defaultSettingsIcon}
              <span class="ha-dock-action-label">${dockAction.label ?? "System"}</span>
            </button>
          `
        : nothing}
    </div>
  `;
}

export interface HaInitialPanelRoute {
  tab: "overview" | "custom" | "system";
  sysTab: "config" | "about";
  entryId?: string;
}

/**
 * Resolve initial panel tab & config_entry from URL query params (e.g. HA Configure redirect `?config_entry=...`)
 * or fallback to repo-config.yml `panelConfig.startTab`.
 */
export function resolveInitialPanelRoute(
  panelConfig?: { startTab?: string; overviewMode?: string; customSubpage?: { enabled?: boolean } },
  search = typeof window !== "undefined" ? window.location.search : "",
): HaInitialPanelRoute {
  const params = new URLSearchParams(search);
  const entryId = params.get("config_entry") || undefined;
  const tabParam = (params.get("tab") || params.get("view") || "").toLowerCase();

  if (entryId || tabParam === "settings" || tabParam === "config") {
    return { tab: "system", sysTab: "config", entryId };
  }
  if (tabParam === "about") {
    return { tab: "system", sysTab: "about" };
  }
  if (tabParam === "custom" && panelConfig?.customSubpage?.enabled !== false) {
    return { tab: "custom", sysTab: "config" };
  }
  if (tabParam === "overview" && panelConfig?.overviewMode !== "disabled") {
    return { tab: "overview", sysTab: "config" };
  }

  const start = panelConfig?.startTab;
  if (start === "settings") return { tab: "system", sysTab: "config" };
  if (start === "about") return { tab: "system", sysTab: "about" };
  if (start === "custom" && panelConfig?.customSubpage?.enabled !== false) {
    return { tab: "custom", sysTab: "config" };
  }
  if (panelConfig?.overviewMode === "disabled" && panelConfig?.customSubpage?.enabled !== false) {
    return { tab: "custom", sysTab: "config" };
  }
  return { tab: "overview", sysTab: "config" };
}
