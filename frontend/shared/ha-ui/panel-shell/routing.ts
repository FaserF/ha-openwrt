export interface HaInitialPanelRoute {
  tab: "overview" | "custom" | "system";
  sysTab: "config" | "about";
  entryId?: string;
  stepId?: string;
  aboutSubTab?: "overview" | "readme" | "issues";
  readmeSectionId?: string;
}

function parseHashParams(hash: string): URLSearchParams {
  const clean = (hash || "").replace(/^#/, "").trim();
  if (!clean) return new URLSearchParams();
  if (clean.includes("=")) return new URLSearchParams(clean);
  return new URLSearchParams(`tab=${encodeURIComponent(clean)}`);
}

export function resolveInitialPanelRoute(
  panelConfig?: { startTab?: string; overviewMode?: string; customSubpage?: { enabled?: boolean } },
  search = typeof window !== "undefined" ? window.location.search : "",
  pathname = typeof window !== "undefined" ? window.location.pathname : "",
  hash = typeof window !== "undefined" ? window.location.hash : "",
): HaInitialPanelRoute {
  const params = new URLSearchParams(search);
  const hashParams = parseHashParams(hash);
  const entryId = params.get("config_entry") || hashParams.get("config_entry") || undefined;
  const stepId = params.get("step") || hashParams.get("step") || undefined;
  const tabParam = (
    params.get("tab") ||
    params.get("view") ||
    hashParams.get("tab") ||
    hashParams.get("view") ||
    ""
  ).toLowerCase();
  const subParam = (params.get("sub") || hashParams.get("sub") || "").toLowerCase();
  const sectionParam = params.get("section") || hashParams.get("section") || undefined;
  const pathLow = (pathname || "").replace(/\/+$/, "").toLowerCase();

  if (
    entryId ||
    tabParam === "settings" ||
    tabParam === "config" ||
    pathLow.endsWith("/settings") ||
    pathLow.endsWith("/config")
  ) {
    return { tab: "system", sysTab: "config", entryId, ...(stepId ? { stepId } : {}) };
  }
  if (tabParam === "about" || pathLow.endsWith("/about")) {
    const aboutSubTab =
      subParam === "readme" || subParam === "issues" || subParam === "overview"
        ? subParam
        : undefined;
    return { tab: "system", sysTab: "about", aboutSubTab, readmeSectionId: sectionParam };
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

/** Build the canonical Home Assistant integration settings URL (optionally scoped to one entry). */
export function buildHaIntegrationUrl(domain: string, entryId?: string): string {
  const base = `/config/integrations/integration/${encodeURIComponent(domain)}`;
  return entryId ? `${base}#config_entry=${encodeURIComponent(entryId)}` : base;
}

/** Build a canonical deep link into a specific tab/entry/section of an embedded HA-UI panel. */
export function buildPanelDeepLink(
  panelUrlPath: string,
  route: {
    tab?: string;
    sysTab?: "config" | "about";
    entryId?: string;
    stepId?: string;
    aboutSubTab?: "overview" | "readme" | "issues";
    readmeSectionId?: string;
  },
): string {
  const cleanPath = `/${panelUrlPath.replace(/^\/+|\/+$/g, "")}`;
  const params = new URLSearchParams();
  if (route.tab === "system") {
    if (route.sysTab === "about") {
      params.set("tab", "about");
      if (route.aboutSubTab && route.aboutSubTab !== "overview") {
        params.set("sub", route.aboutSubTab);
        if (route.aboutSubTab === "readme" && route.readmeSectionId) {
          params.set("section", route.readmeSectionId);
        }
      }
    } else {
      params.set("tab", "settings");
      if (route.entryId) params.set("config_entry", route.entryId);
      if (route.stepId) params.set("step", route.stepId);
    }
  } else if (route.tab && route.tab !== "overview") {
    params.set("tab", route.tab);
  }
  const qs = params.toString();
  return `${cleanPath}${qs ? `?${qs}` : ""}`;
}

export function syncPanelUrl(state: {
  tab?: string;
  sysTab?: "config" | "about";
  entryId?: string;
  stepId?: string;
  aboutSubTab?: string;
  readmeSectionId?: string;
}): void {
  if (typeof window === "undefined" || !window.history?.replaceState) return;
  try {
    const url = new URL(window.location.href);
    const params = url.searchParams;
    params.delete("config_entry");
    params.delete("step");
    params.delete("sub");
    params.delete("section");
    if (state.tab === "system") {
      if (state.sysTab === "about") {
        params.set("tab", "about");
        if (state.aboutSubTab && state.aboutSubTab !== "overview") {
          params.set("sub", state.aboutSubTab);
          if (state.aboutSubTab === "readme" && state.readmeSectionId) {
            params.set("section", state.readmeSectionId);
          }
        }
      } else {
        params.set("tab", "settings");
        if (state.entryId) {
          params.set("config_entry", state.entryId);
        }
        if (state.stepId) {
          params.set("step", state.stepId);
        }
      }
    } else if (state.tab && state.tab !== "overview") {
      params.set("tab", state.tab);
    } else {
      params.delete("tab");
    }
    const nextSearch = params.toString();
    const nextUrl = `${url.pathname}${nextSearch ? `?${nextSearch}` : ""}${url.hash}`;
    const currentUrl = `${window.location.pathname}${window.location.search}${window.location.hash}`;
    if (nextUrl !== currentUrl) {
      window.history.replaceState(window.history.state, "", nextUrl);
    }
  } catch {
    // Ignore restricted history API contexts
  }
}
