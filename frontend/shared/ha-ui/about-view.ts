import { css, html, nothing, type TemplateResult } from "lit";
import { unsafeHTML } from "lit/directives/unsafe-html.js";
import type { HaRepoMeta } from "../vite-repo-meta";
import { renderEmptyState, renderHeroCard, renderSkeletonRows, renderStatusPill } from "./primitives";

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

export const haAboutStyles = css`
  .ha-subtabs {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin-bottom: 14px;
  }
  .ha-subtab {
    border: 1px solid var(--faserf-border, var(--border));
    background: var(--faserf-surface, var(--surface));
    color: var(--faserf-text-muted, var(--muted));
    border-radius: 999px;
    min-height: var(--faserf-tap-min, 44px);
    padding: 8px 14px;
    font: inherit;
    font-size: 0.8rem;
    font-weight: 600;
    cursor: pointer;
    transition: all 180ms var(--ha-ui-spring);
  }
  .ha-subtab.active {
    background: var(--faserf-accent, var(--accent));
    color: var(--faserf-on-accent, var(--accent-fg));
    border-color: transparent;
  }
  .ha-link-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
    gap: 10px;
    margin-bottom: 12px;
  }
  .ha-link-tile {
    display: flex;
    flex-direction: column;
    gap: 4px;
    padding: 12px 14px;
    border-radius: var(--faserf-radius-md, 14px);
    background: var(--faserf-surface, var(--surface));
    border: 1px solid var(--faserf-border, var(--border));
    color: var(--faserf-text, var(--primary-text-color));
    text-decoration: none;
    transition: transform var(--ha-ui-spring-fast), border-color 180ms ease;
  }
  .ha-link-tile:hover {
    border-color: var(--accent);
    transform: translate3d(0, -1px, 0);
  }
  .ha-md h4 {
    margin: 14px 0 6px;
    font-size: 0.94rem;
    color: var(--primary-text-color);
  }
  .ha-md p,
  .ha-md li {
    font-size: 0.85rem;
    line-height: 1.55;
    color: var(--primary-text-color);
  }
  .ha-md code {
    padding: 1px 5px;
    border-radius: 5px;
    background: var(--surface-2);
    font-size: 0.8em;
  }
  .ha-md pre {
    overflow-x: auto;
    padding: 10px 12px;
    border-radius: 10px;
    background: var(--surface-2);
    border: 1px solid var(--ha-ui-glass-border);
    font-size: 0.78rem;
  }
  .ha-md a {
    color: var(--accent);
  }
  .ha-issue-row {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 10px;
    padding: 10px 0;
    border-bottom: 1px solid var(--ha-ui-glass-border);
    text-decoration: none;
    color: inherit;
  }
  .ha-issue-row:last-child {
    border-bottom: none;
  }
  .ha-issue-row:hover strong {
    color: var(--accent);
  }
`;

const GITHUB_ISSUES_TTL_MS = 5 * 60 * 1000;
const _issuesCache = new Map<string, { at: number; items: GitHubIssueItem[] }>();

export async function fetchOpenGitHubIssues(
  githubRepo: string,
  force = false,
): Promise<GitHubIssueItem[]> {
  if (!githubRepo) return [];
  const cached = _issuesCache.get(githubRepo);
  if (!force && cached && Date.now() - cached.at < GITHUB_ISSUES_TTL_MS) {
    return cached.items;
  }
  const controller = typeof AbortController !== "undefined" ? new AbortController() : undefined;
  const timer = controller ? setTimeout(() => controller.abort(), 5000) : undefined;
  try {
    const res = await fetch(`https://api.github.com/repos/${githubRepo}/issues?state=open&per_page=8`, {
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
): TemplateResult {
  const newIssueUrl = meta.issueTracker
    ? `${meta.issueTracker.replace(/\/$/, "")}/new/choose`
    : "";

  return html`
    <div class="ha-tab-enter">
      ${renderHeroCard({
        eyebrow: meta.domain,
        value: meta.name,
        subtitle: `License: ${meta.license}${meta.codeowners.length ? ` • Maintainers: ${meta.codeowners.join(", ")}` : ""}`,
        badge: renderStatusPill(`v${meta.version}`, "accent"),
        actions: newIssueUrl
          ? html`
              <a class="ha-ui-btn primary" href=${newIssueUrl} target="_blank" rel="noopener noreferrer">
                Report Issue
              </a>
            `
          : undefined,
      })}

      <div class="ha-subtabs" role="tablist" aria-label="About sections">
        <button class="ha-subtab ${state.subTab === "overview" ? "active" : ""}" @click=${() => onStateChange({ subTab: "overview" })}>
          Overview & Credits
        </button>
        <button class="ha-subtab ${state.subTab === "readme" ? "active" : ""}" @click=${() => onStateChange({ subTab: "readme" })}>
          README (${meta.readmeSections.length})
        </button>
        <button class="ha-subtab ${state.subTab === "issues" ? "active" : ""}" @click=${() => onStateChange({ subTab: "issues" })}>
          Open Issues ${state.issues ? `(${state.issues.length})` : ""}
        </button>
      </div>

      ${state.subTab === "overview"
        ? html`
            <div class="ha-link-grid">
              ${meta.documentation
                ? html`
                    <a class="ha-link-tile" href=${meta.documentation} target="_blank" rel="noopener noreferrer">
                      <span class="ha-hero-eyebrow">Repository</span>
                      <strong>GitHub & Docs ↗</strong>
                    </a>
                  `
                : nothing}
              ${meta.issueTracker
                ? html`
                    <a class="ha-link-tile" href=${meta.issueTracker} target="_blank" rel="noopener noreferrer">
                      <span class="ha-hero-eyebrow">Support</span>
                      <strong>Issue Tracker ↗</strong>
                    </a>
                  `
                : nothing}
              <div class="ha-link-tile">
                <span class="ha-hero-eyebrow">License</span>
                <strong>${meta.license}</strong>
              </div>
            </div>

            <div class="ha-glass-card">
              <div class="ha-hero-eyebrow">Credits & Attribution</div>
              <p style="margin:8px 0 0;font-size:0.86rem;line-height:1.55">
                Powered by the
                <a href="https://github.com/FaserF/repo-template" target="_blank" rel="noopener noreferrer" style="color:var(--accent);font-weight:600;text-decoration:none">
                  HA-UI Standard (FaserF/repo-template) ↗
                </a>
                — a unified, glassmorphic Home Assistant panel &amp; configuration framework maintained by
                <a href="https://github.com/FaserF" target="_blank" rel="noopener noreferrer" style="color:var(--accent);font-weight:600;text-decoration:none">@FaserF</a>${meta.codeowners.length ? ` (${meta.codeowners.join(", ")})` : ""}.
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
          ? renderReadmeSubView(meta, state, onStateChange)
          : renderIssuesSubView(meta, state, newIssueUrl, onReloadIssues)}
    </div>
  `;
}

function renderReadmeSubView(
  meta: HaRepoMeta,
  state: AboutViewState,
  onStateChange: (patch: Partial<AboutViewState>) => void,
): TemplateResult {
  if (!meta.readmeSections.length) {
    return renderEmptyState({ title: "No README found", subtitle: "Add a README.md to the repository root." });
  }
  const active =
    meta.readmeSections.find((s) => s.id === state.readmeSectionId) ?? meta.readmeSections[0];
  return html`
    <div class="ha-subtabs" aria-label="README chapters">
      ${meta.readmeSections.map(
        (sec) => html`
          <button
            class="ha-subtab ${sec.id === active.id ? "active" : ""}"
            @click=${() => onStateChange({ readmeSectionId: sec.id })}
          >
            ${sec.title}
          </button>
        `,
      )}
    </div>
    <div class="ha-glass-card ha-md">
      <h3 style="margin:0 0 8px;font-size:1.05rem">${active.title}</h3>
      ${unsafeHTML(active.html)}
    </div>
  `;
}

function renderIssuesSubView(
  meta: HaRepoMeta,
  state: AboutViewState,
  newIssueUrl: string,
  onReload?: () => void,
): TemplateResult {
  if (state.issuesLoading) return renderSkeletonRows(4, 52);
  if (state.issuesError) {
    return renderEmptyState({
      title: "Could not load GitHub issues",
      subtitle: state.issuesError,
      actionLabel: onReload ? "Retry" : undefined,
      onAction: onReload,
    });
  }
  const issues = state.issues ?? [];
  if (!issues.length) {
    return renderEmptyState({
      title: "No Open Issues",
      subtitle: meta.githubRepo ? `Everything looks clean in ${meta.githubRepo}.` : "No GitHub repository linked.",
      actionLabel: newIssueUrl ? "Open New Issue" : undefined,
      onAction: newIssueUrl ? () => window.open(newIssueUrl, "_blank", "noopener,noreferrer") : undefined,
    });
  }
  return html`
    <div class="ha-glass-card">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px">
        <span class="ha-hero-eyebrow">Open GitHub Issues (${meta.githubRepo})</span>
        ${onReload ? html`<button class="ha-ui-btn" style="padding:4px 10px;font-size:0.76rem" @click=${onReload}>Refresh</button>` : nothing}
      </div>
      ${issues.map(
        (issue) => html`
          <a class="ha-issue-row" href=${issue.html_url} target="_blank" rel="noopener noreferrer">
            <div>
              <strong>#${issue.number} ${issue.title}</strong>
              <div style="font-size:0.76rem;color:var(--muted);margin-top:3px">
                Opened ${issue.created_at.slice(0, 10)}
              </div>
            </div>
            <div style="display:flex;gap:4px;flex-wrap:wrap">
              ${(issue.labels ?? []).slice(0, 2).map((l) => renderStatusPill(l.name, "accent"))}
            </div>
          </a>
        `,
      )}
    </div>
    <div style="margin-top:14px;padding-top:10px;border-top:1px solid var(--ha-ui-glass-border);font-size:0.74rem;color:var(--muted);text-align:center;" data-faserf-footer>
      <a href="https://github.com/FaserF" target="_blank" rel="noopener noreferrer" data-faserf-footer-profile style="color:var(--accent);margin:0 8px;">@FaserF ↗</a>
      <a href="https://fabiseitz.de/sponsor.html" target="_blank" rel="noopener noreferrer" data-faserf-footer-sponsor style="color:var(--accent);margin:0 8px;">♥ Support / Donate</a>
      <a href="https://github.com/FaserF/repo-template" target="_blank" rel="noopener noreferrer" data-faserf-footer-attribution style="color:var(--accent);margin:0 8px;">FaserF/repo-template</a>
      <div data-faserf-ai-notice style="margin-top:6px;opacity:0.8;">
        AI Transparency: Artificial intelligence assists in developing and maintaining FaserF open-source repositories under human oversight.
      </div>
    </div>
  `;
}
