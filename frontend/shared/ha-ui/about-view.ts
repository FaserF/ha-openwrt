import { html, nothing, type TemplateResult } from "lit";
import { unsafeHTML } from "lit/directives/unsafe-html.js";
import type { HaRepoMeta } from "../vite-repo-meta";
import { haAboutStyles, renderOwnerLinks, renderPersistentFooter } from "./about-view-styles";
import { buildHaIntegrationUrl, navigateToHaPath } from "./panel-shell";
import { renderEmptyState, renderHeroCard, renderSkeletonRows, renderStatusPill } from "./primitives";

export { haAboutStyles };

export interface GitHubIssueItem {
  number: number;
  title: string;
  html_url: string;
  created_at: string;
  labels?: Array<{ name: string; color?: string }>;
}

export type AboutSubTab = "overview" | "readme" | "issues";

export interface AboutViewState {
  subTab: AboutSubTab;
  readmeSectionId: string;
  issues?: GitHubIssueItem[];
  issuesLoading?: boolean;
  issuesError?: string;
}

export interface AboutViewRenderOptions {
  locale?: "en" | "de";
  standalone?: boolean;
  onNavigateHa?: (path: string) => void;
  onCopyText?: (text: string) => void;
  onOpenSettings?: () => void;
}

const GITHUB_ISSUES_TTL_MS = 5 * 60 * 1000;
const _issuesCache = new Map<string, { at: number; items: GitHubIssueItem[] }>();

export async function fetchOpenGitHubIssues(
  githubRepo: string,
  force = false,
  hass?: { callWS?: (msg: Record<string, unknown>) => Promise<unknown> },
): Promise<GitHubIssueItem[]> {
  if (!githubRepo) return [];
  const cached = _issuesCache.get(githubRepo);
  if (!force && cached && Date.now() - cached.at < GITHUB_ISSUES_TTL_MS) {
    return cached.items;
  }
  const apiPath = `/repos/${githubRepo}/issues?state=open&per_page=8`;
  if (hass && typeof hass.callWS === "function") {
    try {
      const wsRes = (await hass.callWS({
        type: "ha_sentinel/github_proxy",
        path: apiPath,
      })) as { status?: number; data?: Array<GitHubIssueItem & { pull_request?: unknown }> };
      if (wsRes?.status === 200 && Array.isArray(wsRes.data)) {
        const items = wsRes.data.filter((item) => !item.pull_request);
        _issuesCache.set(githubRepo, { at: Date.now(), items });
        return items;
      }
    } catch {
      // Fall back to direct unauthenticated fetch if HA Sentinel WS is unavailable.
    }
  }
  const controller = typeof AbortController !== "undefined" ? new AbortController() : undefined;
  const timer = controller ? setTimeout(() => controller.abort(), 5000) : undefined;
  try {
    const res = await fetch(`https://api.github.com${apiPath}`, {
      headers: { Accept: "application/vnd.github+json" },
      signal: controller?.signal,
    });
    if (!res.ok) throw new Error(`GitHub API ${res.status}`);
    const data = (await res.json()) as Array<GitHubIssueItem & { pull_request?: unknown }>;
    const items = data.filter((item) => !item.pull_request);
    _issuesCache.set(githubRepo, { at: Date.now(), items });
    return items;
  } catch (err) {
    if (cached) return cached.items;
    throw err;
  } finally {
    if (timer !== undefined) clearTimeout(timer);
  }
}

export function renderAboutView(
  meta: HaRepoMeta,
  state: AboutViewState,
  onStateChange: (patch: Partial<AboutViewState>) => void,
  onReloadIssues?: () => void,
  opts?: AboutViewRenderOptions,
): TemplateResult {
  const de = opts?.locale === "de";
  const newIssueUrl = meta.issueTracker
    ? `${meta.issueTracker.replace(/\/$/, "")}/new/choose`
    : "";
  const releasesUrl = meta.githubRepo
    ? `https://github.com/${meta.githubRepo}/releases`
    : "";
  const haSettingsUrl = buildHaIntegrationUrl(meta.domain);
  const goHa = (path: string) => {
    if (opts?.onNavigateHa) opts.onNavigateHa(path);
    else navigateToHaPath(path);
  };
  const diagLabel = `${meta.domain} v${meta.version}`;

  return html`
    <div class="ha-tab-enter">
      ${renderHeroCard({
        eyebrow: meta.domain,
        value: meta.name,
        subtitle: `${de ? "Lizenz" : "License"}: ${meta.license}${meta.codeowners.length ? ` • ${de ? "Betreuer" : "Maintainers"}: ${meta.codeowners.join(", ")}` : ""}`,
        badge: renderStatusPill(`v${meta.version}`, "accent"),
        actions: html`
          ${opts?.onOpenSettings
            ? html`
                <button type="button" class="ha-ui-btn" @click=${opts.onOpenSettings}>
                  ${de ? "Einstellungen" : "Settings"}
                </button>
              `
            : nothing}
          ${newIssueUrl
            ? html`
                <a class="ha-ui-btn primary" href=${newIssueUrl} target="_blank" rel="noopener noreferrer">
                  ${de ? "Problem melden" : "Report Issue"}
                </a>
              `
            : nothing}
        `,
      })}

      <div class="ha-subtabs" role="tablist" aria-label=${de ? "Über-Bereiche" : "About sections"}>
        <button
          type="button"
          role="tab"
          aria-selected=${state.subTab === "overview" ? "true" : "false"}
          class="ha-subtab ${state.subTab === "overview" ? "active" : ""}"
          @click=${() => onStateChange({ subTab: "overview" })}
        >
          ${de ? "Übersicht & Credits" : "Overview & Credits"}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected=${state.subTab === "readme" ? "true" : "false"}
          class="ha-subtab ${state.subTab === "readme" ? "active" : ""}"
          @click=${() => onStateChange({ subTab: "readme" })}
        >
          README (${meta.readmeSections.length})
        </button>
        <button
          type="button"
          role="tab"
          aria-selected=${state.subTab === "issues" ? "true" : "false"}
          class="ha-subtab ${state.subTab === "issues" ? "active" : ""}"
          @click=${() => onStateChange({ subTab: "issues" })}
        >
          ${de ? "Offene Issues" : "Open Issues"} ${state.issues ? `(${state.issues.length})` : ""}
        </button>
      </div>

      ${state.subTab === "overview"
        ? html`
            <div class="ha-link-grid">
              ${meta.documentation
                ? html`
                    <a class="ha-link-tile" href=${meta.documentation} target="_blank" rel="noopener noreferrer">
                      <span class="ha-hero-eyebrow">Repository</span>
                      <strong>GitHub &amp; Docs ↗</strong>
                      <span class="ha-link-tile-sub">${meta.githubRepo || (de ? "Dokumentation öffnen" : "Open documentation")}</span>
                    </a>
                  `
                : nothing}
              ${releasesUrl
                ? html`
                    <a class="ha-link-tile" href=${releasesUrl} target="_blank" rel="noopener noreferrer">
                      <span class="ha-hero-eyebrow">${de ? "Änderungen" : "Changelog"}</span>
                      <strong>${de ? "Releases & Hinweise ↗" : "Releases & Notes ↗"}</strong>
                      <span class="ha-link-tile-sub">v${meta.version}</span>
                    </a>
                  `
                : nothing}
              ${meta.issueTracker
                ? html`
                    <a class="ha-link-tile" href=${meta.issueTracker} target="_blank" rel="noopener noreferrer">
                      <span class="ha-hero-eyebrow">Support</span>
                      <strong>Issue Tracker ↗</strong>
                      <span class="ha-link-tile-sub">${de ? "Bugs & Ideen melden" : "Report bugs & features"}</span>
                    </a>
                  `
                : nothing}
              ${!opts?.standalone
                ? html`
                    <a
                      class="ha-link-tile"
                      href=${haSettingsUrl}
                      target="_top"
                      @click=${(e: Event) => {
                        if (opts?.onNavigateHa) {
                          e.preventDefault();
                          goHa(haSettingsUrl);
                        }
                      }}
                    >
                      <span class="ha-hero-eyebrow">Home Assistant</span>
                      <strong>${de ? "Geräte & Dienste ↗" : "Devices & Services ↗"}</strong>
                      <span class="ha-link-tile-sub">${meta.domain}</span>
                    </a>
                  `
                : nothing}
              ${opts?.onCopyText
                ? html`
                    <button
                      type="button"
                      class="ha-link-tile"
                      @click=${() => opts.onCopyText?.(diagLabel)}
                    >
                      <span class="ha-hero-eyebrow">${de ? "Diagnose-Info" : "Diagnostic Info"}</span>
                      <strong>${diagLabel}</strong>
                      <span class="ha-link-tile-sub">${de ? "Zum Kopieren tippen" : "Tap to copy for bug reports"}</span>
                    </button>
                  `
                : html`
                    <div class="ha-link-tile" style="cursor:default">
                      <span class="ha-hero-eyebrow">${de ? "Lizenz" : "License"}</span>
                      <strong>${meta.license}</strong>
                      <span class="ha-link-tile-sub">${diagLabel}</span>
                    </div>
                  `}
            </div>

            <div class="ha-glass-card">
              <div class="ha-hero-eyebrow">${de ? "Credits & Danksagung" : "Credits & Attribution"}</div>
              <p style="margin:8px 0 0;font-size:0.86rem;line-height:1.55">
                ${de ? "Basierend auf dem " : "Powered by the "}
                <a href="https://github.com/FaserF/repo-template" target="_blank" rel="noopener noreferrer" class="ha-about-owner">
                  HA-UI Standard (FaserF/repo-template) ↗
                </a>
                ${de
                  ? " — einem einheitlichen, modernen Home-Assistant-Panel- und Konfigurationsframework von "
                  : " — a unified, glassmorphic Home Assistant panel & configuration framework maintained by "}
                <a href="https://github.com/FaserF" target="_blank" rel="noopener noreferrer" class="ha-about-owner">@FaserF</a>${meta.codeowners.length ? html` (${renderOwnerLinks(meta.codeowners)})` : ""}.
              </p>
              ${meta.credits.length
                ? html`
                    <div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:10px">
                      ${meta.credits.map((c) => renderStatusPill(c, "neutral"))}
                    </div>
                  `
                : nothing}
            </div>
          `
        : state.subTab === "readme"
          ? renderReadmeSubView(meta, state, onStateChange, de)
          : renderIssuesSubView(meta, state, newIssueUrl, de, onReloadIssues)}

      ${renderPersistentFooter(de)}
    </div>
  `;
}

function renderReadmeSubView(
  meta: HaRepoMeta,
  state: AboutViewState,
  onStateChange: (patch: Partial<AboutViewState>) => void,
  de: boolean,
): TemplateResult {
  if (!meta.readmeSections.length) {
    return renderEmptyState({
      title: de ? "Keine README gefunden" : "No README found",
      subtitle: de ? "Lege eine README.md im Repository-Root an." : "Add a README.md to the repository root.",
    });
  }
  const active =
    meta.readmeSections.find((s) => s.id === state.readmeSectionId) ?? meta.readmeSections[0];
  return html`
    <div class="ha-subtabs" role="tablist" aria-label=${de ? "README-Kapitel" : "README chapters"}>
      ${meta.readmeSections.map(
        (sec) => html`
          <button
            type="button"
            role="tab"
            aria-selected=${sec.id === active.id ? "true" : "false"}
            class="ha-subtab ${sec.id === active.id ? "active" : ""}"
            @click=${() => onStateChange({ readmeSectionId: sec.id })}
          >
            ${sec.title}
          </button>
        `,
      )}
    </div>
    <div class="ha-glass-card ha-md">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px">
        <h3 style="margin:0;font-size:1.05rem">${active.title}</h3>
        ${meta.documentation
          ? html`
              <a class="ha-ui-btn" style="padding:4px 10px;font-size:0.74rem;min-height:var(--faserf-tap-min,44px)" href=${meta.documentation} target="_blank" rel="noopener noreferrer">
                GitHub ↗
              </a>
            `
          : nothing}
      </div>
      ${unsafeHTML(active.html)}
    </div>
  `;
}

function renderIssuesSubView(
  meta: HaRepoMeta,
  state: AboutViewState,
  newIssueUrl: string,
  de: boolean,
  onReload?: () => void,
): TemplateResult {
  if (state.issuesLoading) return renderSkeletonRows(4, 52);
  if (state.issuesError) {
    return renderEmptyState({
      title: de ? "GitHub-Issues konnten nicht geladen werden" : "Could not load GitHub issues",
      subtitle: state.issuesError,
      actionLabel: onReload ? (de ? "Erneut versuchen" : "Retry") : undefined,
      onAction: onReload,
    });
  }
  const issues = state.issues ?? [];
  if (!issues.length) {
    return renderEmptyState({
      title: de ? "Keine offenen Issues" : "No Open Issues",
      subtitle: meta.githubRepo
        ? de
          ? `Alles sieht sauber aus in ${meta.githubRepo}.`
          : `Everything looks clean in ${meta.githubRepo}.`
        : de
          ? "Kein GitHub-Repository verknüpft."
          : "No GitHub repository linked.",
      actionLabel: newIssueUrl ? (de ? "Neues Issue öffnen" : "Open New Issue") : undefined,
      onAction: newIssueUrl ? () => window.open(newIssueUrl, "_blank", "noopener,noreferrer") : undefined,
    });
  }
  return html`
    <div class="ha-glass-card">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;gap:8px;flex-wrap:wrap">
        <span class="ha-hero-eyebrow">${de ? "Offene GitHub-Issues" : "Open GitHub Issues"} (${meta.githubRepo})</span>
        ${onReload
          ? html`<button type="button" class="ha-ui-btn" style="padding:4px 10px;font-size:0.76rem;min-height:var(--faserf-tap-min,44px)" @click=${onReload}>${de ? "Aktualisieren" : "Refresh"}</button>`
          : nothing}
      </div>
      ${issues.map(
        (issue) => html`
          <a class="ha-issue-row" href=${issue.html_url} target="_blank" rel="noopener noreferrer">
            <div>
              <strong>#${issue.number} ${issue.title}</strong>
              <div style="font-size:0.76rem;color:var(--muted);margin-top:3px">
                ${de ? "Erstellt am" : "Opened"} ${issue.created_at.slice(0, 10)}
              </div>
            </div>
            <div style="display:flex;gap:4px;flex-wrap:wrap">
              ${(issue.labels ?? []).slice(0, 2).map((l) => renderStatusPill(l.name, "accent"))}
            </div>
          </a>
        `,
      )}
    </div>
  `;
}
