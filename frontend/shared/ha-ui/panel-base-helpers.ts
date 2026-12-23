import { svg } from "lit";
import type { HaRepoMeta } from "../vite-repo-meta";
import { resolveInitialPanelRoute, type HaNavItem } from "../ha-panel-shell";
import type { AboutViewState } from "./about-view";
import { extractFlowValues, type ConfigViewState, type HaOptionsFlowStep } from "./config-view";
import type { AutoOverviewState } from "./overview-view";
import type { HaPanelTabDef, HaSystemSubTab } from "./panel-base";
import type { HaResilienceState } from "./resilience";

export interface ResolvedPanelRoutePatch {
  shouldApply: boolean;
  tab: string;
  sysTab: HaSystemSubTab;
  preferredEntryId?: string;
  aboutPatch?: Partial<AboutViewState>;
  shouldLoadConfig: boolean;
}

export function createInitialOverviewState(): AutoOverviewState {
  return {
    entities: [],
    devices: {},
    query: "",
    platformFilter: "all",
    expandedEntityIds: {},
  };
}

export function createInitialAboutState(): AboutViewState {
  return {
    subTab: "overview",
    readmeSectionId: "overview",
  };
}

export function createInitialResilienceState(): HaResilienceState {
  return {
    status: "online",
    queuedCount: 0,
    secondsToRetry: 15,
    isRetrying: false,
    lowPerf: false,
  };
}

export function isGermanLocale(hass: unknown): boolean {
  const obj = hass as { locale?: { language?: string }; language?: string } | undefined;
  const lang = (obj?.locale?.language ?? obj?.language ?? "").toLowerCase();
  return lang.startsWith("de");
}

export function resolvePanelRouteUpdate(
  meta: HaRepoMeta,
  route: { path?: string; prefix?: string } | undefined,
  domainTabs: HaPanelTabDef[],
  hasHass: boolean,
  cfg: ConfigViewState,
  isInitial: boolean,
): ResolvedPanelRoutePatch {
  const pathname =
    route?.path || (typeof window !== "undefined" ? window.location.pathname : "");
  const search = typeof window !== "undefined" ? window.location.search : "";
  const hash = typeof window !== "undefined" ? window.location.hash : "";
  const resolved = resolveInitialPanelRoute(meta.panelConfig, search, pathname, hash);
  const hasExplicitRoute =
    Boolean(resolved.entryId) ||
    /[?&](tab|view|config_entry|step)=/i.test(search) ||
    /(config_entry=|tab=|settings|about)/i.test(hash) ||
    /\/(settings|config|about)\/?$/i.test(pathname);
  if (!isInitial && !hasExplicitRoute) {
    return {
      shouldApply: false,
      tab: "",
      sysTab: "config",
      shouldLoadConfig: false,
    };
  }
  const tabMatch = /[?&]tab=([a-z0-9_-]+)/i.exec(search);
  const requestedTab = tabMatch?.[1]?.toLowerCase();
  const domainTabIds = domainTabs.map((t) => t.id.toLowerCase());
  const tab = requestedTab && domainTabIds.includes(requestedTab) ? requestedTab : resolved.tab;
  const aboutPatch =
    resolved.aboutSubTab || resolved.readmeSectionId
      ? {
          ...(resolved.aboutSubTab ? { subTab: resolved.aboutSubTab } : {}),
          ...(resolved.readmeSectionId ? { readmeSectionId: resolved.readmeSectionId } : {}),
        }
      : undefined;
  const shouldLoadConfig = Boolean(
    !isInitial &&
      hasHass &&
      tab === "system" &&
      resolved.sysTab === "config" &&
      !cfg.loading &&
      (!cfg.entries || (resolved.entryId && cfg.selectedEntryId !== resolved.entryId)),
  );
  return {
    shouldApply: true,
    tab,
    sysTab: resolved.sysTab,
    preferredEntryId: resolved.entryId,
    aboutPatch,
    shouldLoadConfig,
  };
}

export function buildPanelUrlParams(
  tab: string,
  sysTab: HaSystemSubTab,
  selectedEntryId: string | undefined,
  preferredEntryId: string | undefined,
  about: AboutViewState,
): {
  tab: string;
  sysTab: HaSystemSubTab;
  entryId?: string;
  aboutSubTab: AboutViewState["subTab"];
  readmeSectionId: string;
} {
  return {
    tab,
    sysTab,
    entryId: tab === "system" && sysTab === "config"
      ? selectedEntryId ?? preferredEntryId
      : undefined,
    aboutSubTab: about.subTab,
    readmeSectionId: about.readmeSectionId,
  };
}

export function applyOptionsFlowNextStep(
  cfg: ConfigViewState,
  next: HaOptionsFlowStep,
  isGerman: boolean,
): ConfigViewState {
  if (next.type === "form" || next.type === "menu") {
    const hist = [...(cfg.stepHistory ?? []), next.step_id || next.type];
    const nextInitial = next.type === "form" ? extractFlowValues(next) : cfg.initialValues;
    return {
      ...cfg,
      saving: false,
      flow: next,
      stepHistory: hist,
      values: next.type === "form" ? { ...nextInitial } : cfg.values,
      initialValues: nextInitial,
      dirty: false,
    };
  }
  return {
    ...cfg,
    saving: false,
    flow: next,
    dirty: false,
    savedMsg: isGerman ? "Einstellungen gespeichert." : "Settings saved.",
  };
}

export function buildPanelNavTabs(
  meta: HaRepoMeta,
  domainTabs: HaPanelTabDef[],
  activeTab: string,
  entityCount: number,
  isGerman: boolean,
): {
  tabs: HaNavItem<string>[];
  overviewEnabled: boolean;
  customEnabled: boolean;
  defaultTab: string;
  activeDomainTab: HaPanelTabDef | undefined;
  activePrimary: string;
} {
  const cfg = meta.panelConfig;
  const overviewEnabled = cfg?.overviewMode !== "disabled";
  const customEnabled = domainTabs.length === 0 && cfg?.customSubpage?.enabled !== false;
  const tabs: HaNavItem<string>[] = [];

  const overviewItem: HaNavItem<string> = {
    id: "overview",
    label: isGerman ? "Übersicht" : "Overview",
    badge: entityCount || undefined,
    icon: svg`<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>`,
  };
  const customItem: HaNavItem<string> = {
    id: "custom",
    label: cfg?.customSubpage?.label || "Details",
    icon: svg`<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 2l3 7h7l-5.5 4.2 2.1 6.8L12 16l-6.6 4 2.1-6.8L2 9h7z"/></svg>`,
  };

  if (overviewEnabled) tabs.push(overviewItem);
  for (const dt of domainTabs) {
    tabs.push({ id: dt.id, label: dt.label, icon: dt.icon, badge: dt.badge });
  }
  if (customEnabled) tabs.push(customItem);

  const defaultTab: string = overviewEnabled ? "overview" : (domainTabs[0]?.id ?? "custom");
  const activeDomainTab = domainTabs.find((dt) => dt.id === activeTab);
  const activePrimary: string = activeTab === "system" ? "" : activeTab;

  return { tabs, overviewEnabled, customEnabled, defaultTab, activeDomainTab, activePrimary };
}
