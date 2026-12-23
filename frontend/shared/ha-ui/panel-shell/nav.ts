import { html, nothing, type TemplateResult } from "lit";
import "@faserf/ui-core";
import {
  applyTheme,
  getStoredThemeState,
  type FaserfThemePreference,
} from "@faserf/ui-core/theme";
import type { FaserfThemeId } from "../tokens.css";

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

export function navigateToHaPath(path: string, replace = false): void {
  const targetPath = path || "/";
  try {
    const win = window.parent && window.parent !== window ? window.parent : window;
    if (win.history?.pushState) {
      if (replace) {
        win.history.replaceState(win.history.state, "", targetPath);
      } else {
        win.history.pushState(null, "", targetPath);
      }
      win.dispatchEvent(new CustomEvent("location-changed", { detail: { replace } }));
      return;
    }
  } catch {
    // Cross-origin or sandboxed iframe fallback
  }
  try {
    window.parent?.location?.assign(targetPath);
  } catch {
    window.location.assign(targetPath);
  }
}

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

export function syncHostFaserfTheme(
  host: HTMLElement,
  haDarkMode?: boolean,
): FaserfThemeId {
  const state = getStoredThemeState(host);
  const hostDark =
    typeof haDarkMode === "boolean"
      ? haDarkMode
      : (host as HTMLElement & { hass?: { themes?: { darkMode?: boolean } } }).hass?.themes?.darkMode;
  const effectiveTheme =
    state.theme === "auto" && typeof hostDark === "boolean"
      ? (hostDark ? "dark" : "light")
      : state.theme;
  applyTheme(effectiveTheme, effectiveTheme === "dark" ? state.oled : false, {
    root: host,
    persist: false,
  });
  return effectiveTheme as FaserfThemeId;
}

export function renderThemeSwitcher(
  host: HTMLElement,
  onChange?: (theme: FaserfThemeId) => void,
): TemplateResult {
  const state = getStoredThemeState(host);
  return html`
    <faserf-theme-switch
      .theme=${state.theme as FaserfThemePreference}
      .oled=${state.oled}
      @change=${(e: CustomEvent<{ theme: FaserfThemePreference; oled: boolean }>) => {
        applyTheme(e.detail.theme, e.detail.oled, { root: host, persist: true });
        onChange?.(e.detail.theme as FaserfThemeId);
        (host as HTMLElement & { requestUpdate?: () => void }).requestUpdate?.();
      }}
    ></faserf-theme-switch>
  `;
}

export interface HaTopBarOptions {
  host: HTMLElement;
  title: string;
  icon: TemplateResult;
  actions?: TemplateResult;
  showSidebarToggle?: boolean;
  showBack?: boolean;
  standalone?: boolean;
  onBack?: () => void;
}

export function renderHaTopBar(opts: HaTopBarOptions): TemplateResult {
  if (!opts.host.hasAttribute("data-faserf-theme")) {
    syncHostFaserfTheme(opts.host);
  }
  const showMenu = opts.standalone ? false : (opts.showSidebarToggle ?? true);
  const showBack = opts.standalone ? false : (opts.showBack ?? true);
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
