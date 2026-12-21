/**
 * @faserf/ha-ui Universal Redacted Diagnostics & Issue Reporter (v6.2).
 * Harvested from ha-sentinel/frontend/panel/src/report-issue-tab.ts.
 */
import { css, html, nothing, type TemplateResult } from "lit";

const REDACT_PATTERNS: ReadonlyArray<[RegExp, string]> = [
  [/-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----/g, "[REDACTED_PRIVATE_KEY]"],
  [/\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9_]{20,255}\b|\bgithub_pat_[A-Za-z0-9_]{20,255}\b/g, "[REDACTED_TOKEN]"],
  [/\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b/g, "[REDACTED_TOKEN]"],
  [/((?:Authorization|X-Api-Key|X-Auth-Token|Cookie|Set-Cookie)\s*[:=]\s*(?:(?:Bearer|Basic|Token)\s+)?)([^\s;"']+)/gi, "$1[REDACTED_TOKEN]"],
  [/(\bBearer\s+)([A-Za-z0-9._~+/=-]{8,})/gi, "$1[REDACTED_TOKEN]"],
  [/\b([a-zA-Z][a-zA-Z0-9+.-]*:\/\/)([^:@/\s]+):([^@/\s]+)@/g, "$1[REDACTED_CRED]@"],
  [/((?:password|passwd|pwd|secret|token|api[_-]?key|access_token|refresh_token|client_secret|pin|passphrase|session_id|session_token|cookie)\s*[:=]\s*['"]?)([^\s'",;}\]]+)/gi, "$1[REDACTED_SECRET]"],
  [/\b[a-zA-Z0-9](?:[a-zA-Z0-9-]*[a-zA-Z0-9])?(?:\.[a-zA-Z0-9-]+)*\.(?:ts\.net|local|lan|home\.arpa|internal|fritz\.box)\b/gi, "[REDACTED_HOST]"],
  [/\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b/g, "[REDACTED_EMAIL]"],
  [/\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b/g, "[REDACTED_IP]"],
  [/\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b/g, "[REDACTED_MAC]"],
];

export function redactDiagnosticsText(input: string): string {
  let out = String(input ?? "");
  for (const [re, replacement] of REDACT_PATTERNS) {
    out = out.replace(re, replacement);
  }
  return out;
}

export function buildGitHubIssueUrl(
  githubRepo: string,
  title: string,
  body: string,
  labels: ReadonlyArray<string> = [],
): string {
  const safeRepo = githubRepo.replace(/^\/+|\/+$/g, "");
  const params = new URLSearchParams();
  if (title.trim()) params.set("title", redactDiagnosticsText(title.trim()));
  if (body.trim()) params.set("body", redactDiagnosticsText(body.trim()).slice(0, 6000));
  if (labels.length > 0) params.set("labels", labels.join(","));
  return `https://github.com/${safeRepo}/issues/new?${params.toString()}`;
}

export interface IssueReporterCardOptions {
  githubRepo: string;
  title: string;
  description: string;
  diagnostics?: string;
  includeDiagnostics?: boolean;
  environment?: Record<string, string | number | undefined>;
  labels?: ReadonlyArray<string>;
  error?: string;
  onTitleChange: (v: string) => void;
  onDescriptionChange: (v: string) => void;
  onToggleDiagnostics?: (checked: boolean) => void;
  onCopy?: (payload: string) => void;
}

export const haIssueReporterStyles = css`
  .ha-ir-card {
    background: var(--faserf-surface);
    border: 1px solid var(--faserf-border);
    border-radius: var(--faserf-radius-lg, 18px);
    padding: 16px;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }
  .ha-ir-field label {
    display: block;
    font-size: var(--faserf-text-sm, 0.875rem);
    font-weight: 600;
    margin-bottom: 4px;
    color: var(--faserf-text);
  }
  .ha-ir-input,
  .ha-ir-textarea {
    width: 100%;
    box-sizing: border-box;
    padding: 10px 12px;
    border-radius: var(--faserf-radius-sm, 10px);
    border: 1px solid var(--faserf-border);
    background: var(--faserf-surface-2);
    color: var(--faserf-text);
    font: inherit;
    min-height: var(--faserf-tap-min, 44px);
  }
  .ha-ir-textarea {
    min-height: 96px;
    resize: vertical;
  }
  .ha-ir-pre {
    margin: 0;
    white-space: pre-wrap;
    word-break: break-word;
    background: var(--faserf-surface-2);
    border: 1px solid var(--faserf-border);
    border-radius: var(--faserf-radius-sm, 10px);
    padding: 12px;
    font-family: var(--faserf-font-mono);
    font-size: var(--faserf-text-xs, 0.78rem);
    max-height: 240px;
    overflow: auto;
  }
`;

export function renderIssueReporterCard(opts: IssueReporterCardOptions): TemplateResult {
  const includeDiag = opts.includeDiagnostics ?? true;
  const envLines = Object.entries(opts.environment ?? {})
    .filter(([, v]) => v !== undefined && v !== "")
    .map(([k, v]) => `- **${k}:** ${redactDiagnosticsText(String(v))}`);
  const sections = [
    opts.description.trim() || "(Describe the issue and steps to reproduce)",
    envLines.length ? `### Environment\n${envLines.join("\n")}` : "",
    includeDiag && opts.diagnostics?.trim()
      ? `### Redacted Diagnostics\n\`\`\`\n${redactDiagnosticsText(opts.diagnostics.trim()).slice(0, 3500)}\n\`\`\``
      : "",
  ].filter(Boolean);
  const fullBody = sections.join("\n\n");
  const issueUrl = buildGitHubIssueUrl(opts.githubRepo, opts.title, fullBody, opts.labels);

  return html`
    <div class="ha-ir-card">
      <div class="ha-ir-field">
        <label for="ha-ir-title">Issue Title</label>
        <input
          id="ha-ir-title"
          class="ha-ir-input"
          type="text"
          .value=${opts.title}
          placeholder="[Bug]: Brief summary"
          @input=${(e: Event) => opts.onTitleChange((e.target as HTMLInputElement).value)}
        />
      </div>
      <div class="ha-ir-field">
        <label for="ha-ir-desc">Description</label>
        <textarea
          id="ha-ir-desc"
          class="ha-ir-textarea"
          .value=${opts.description}
          placeholder="What happened, and what did you expect?"
          @input=${(e: Event) => opts.onDescriptionChange((e.target as HTMLTextAreaElement).value)}
        ></textarea>
      </div>
      ${opts.diagnostics && opts.onToggleDiagnostics
        ? html`
            <label style="display:flex;align-items:center;gap:8px;min-height:var(--faserf-tap-min,44px);font-size:var(--faserf-text-sm,0.875rem);cursor:pointer;">
              <input
                type="checkbox"
                .checked=${includeDiag}
                @change=${(e: Event) => opts.onToggleDiagnostics?.((e.target as HTMLInputElement).checked)}
              />
              Attach automatically redacted diagnostics preview
            </label>
          `
        : nothing}
      ${opts.error
        ? html`<div role="alert" style="padding:10px 12px;border-radius:var(--faserf-radius-sm,10px);background:var(--faserf-err-soft);color:var(--faserf-err);font-size:var(--faserf-text-sm,0.875rem);">${opts.error}</div>`
        : nothing}
      <details>
        <summary style="cursor:pointer;font-size:var(--faserf-text-sm,0.875rem);font-weight:600;color:var(--faserf-text-muted);min-height:var(--faserf-tap-min,44px);display:flex;align-items:center;">Preview redacted payload</summary>
        <pre class="ha-ir-pre">${fullBody}</pre>
      </details>
      <div style="display:flex;flex-wrap:wrap;gap:8px;justify-content:flex-end;">
        ${opts.onCopy
          ? html`<button type="button" class="ha-fe-btn" style="min-height:var(--faserf-tap-min,44px);padding:0 14px;border-radius:999px;border:1px solid var(--faserf-border);background:var(--faserf-surface-2);color:var(--faserf-text);font:inherit;font-weight:600;cursor:pointer;" @click=${() => opts.onCopy?.(fullBody)}>Copy Report</button>`
          : nothing}
        <a
          href=${issueUrl}
          target="_blank"
          rel="noopener noreferrer"
          style="min-height:var(--faserf-tap-min,44px);padding:0 16px;border-radius:999px;background:var(--faserf-accent);color:var(--faserf-on-accent);text-decoration:none;display:inline-flex;align-items:center;font-weight:600;font-size:var(--faserf-text-sm,0.875rem);"
        >Open on GitHub</a>
      </div>
    </div>
  `;
}
