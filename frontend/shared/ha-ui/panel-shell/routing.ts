export interface HaInitialPanelRoute {
  tab: "overview" | "custom" | "system";
  sysTab: "config" | "about";
  entryId?: string;
  aboutSubTab?: "overview" | "readme" | "issues";
  readmeSectionId?: string;
}

export function resolveInitialPanelRoute(
  panelConfig?: { startTab?: string; overviewMode?: string; customSubpage?: { enabled?: boolean } },
  search = typeof window !== "undefined" ? window.location.search : "",
  pathname = typeof window !== "undefined" ? window.location.pathname : "",
): HaInitialPanelRoute {
  const params = new URLSearchParams(search);
  const entryId = params.get("config_entry") || undefined;
  const tabParam = (params.get("tab") || params.get("view") || "").toLowerCase();
  const subParam = (params.get("sub") || "").toLowerCase();
  const sectionParam = params.get("section") || undefined;
  const pathLow = (pathname || "").replace(/\/+$/, "").toLowerCase();

  if (
    entryId ||
    tabParam === "settings" ||
    tabParam === "config" ||
    pathLow.endsWith("/settings") ||
    pathLow.endsWith("/config")
  ) {
    return { tab: "system", sysTab: "config", entryId };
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

export function syncPanelUrl(state: {
  tab?: string;
  sysTab?: "config" | "about";
  entryId?: string;
  aboutSubTab?: string;
  readmeSectionId?: string;
}): void {
  if (typeof window === "undefined" || !window.history?.replaceState) return;
  try {
    const url = new URL(window.location.href);
    const params = url.searchParams;
    params.delete("config_entry");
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
