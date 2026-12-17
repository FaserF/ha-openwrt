import { existsSync, readdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import type { Plugin } from "vite";

export interface ReadmeSection {
  id: string;
  title: string;
  html: string;
}

export interface HaRepoMeta {
  name: string;
  domain: string;
  version: string;
  githubRepo: string;
  documentation: string;
  issueTracker: string;
  codeowners: string[];
  license: string;
  credits: string[];
  readmeSections: ReadmeSection[];
}

function escapeHtml(s: string): string {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function mdToHtml(md: string): string {
  const lines = md.replace(/\r\n/g, "\n").split("\n");
  const out: string[] = [];
  let inCode = false;
  let inList = false;

  const closeList = () => {
    if (inList) {
      out.push("</ul>");
      inList = false;
    }
  };

  const inline = (txt: string) =>
    escapeHtml(txt)
      .replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/\[([^\]]+)\]\((https?:\/\/[^)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');

  for (const raw of lines) {
    const line = raw.trimEnd();
    if (line.startsWith("```")) {
      closeList();
      out.push(inCode ? "</code></pre>" : "<pre><code>");
      inCode = !inCode;
      continue;
    }
    if (inCode) {
      out.push(escapeHtml(raw));
      continue;
    }
    if (!line.trim()) {
      closeList();
      continue;
    }
    if (line.startsWith("<!--") || line.startsWith("<p ") || line.startsWith("</p>") || line.startsWith("<img ")) {
      continue;
    }
    const h3 = line.match(/^###\s+(.+)/);
    if (h3) {
      closeList();
      out.push(`<h4>${inline(h3[1])}</h4>`);
      continue;
    }
    const li = line.match(/^[-*]\s+(.+)/);
    if (li) {
      if (!inList) {
        out.push("<ul>");
        inList = true;
      }
      out.push(`<li>${inline(li[1])}</li>`);
      continue;
    }
    closeList();
    out.push(`<p>${inline(line)}</p>`);
  }
  closeList();
  if (inCode) out.push("</code></pre>");
  return out.join("\n");
}

function parseReadmeSections(md: string): ReadmeSection[] {
  const parts = md.replace(/\r\n/g, "\n").split(/^##\s+/m);
  const sections: ReadmeSection[] = [];
  if (parts[0]?.trim()) {
    const intro = parts[0].replace(/^#\s+.+\n?/m, "").trim();
    if (intro) {
      sections.push({ id: "overview", title: "Overview", html: mdToHtml(intro) });
    }
  }
  for (let i = 1; i < parts.length; i++) {
    const nl = parts[i].indexOf("\n");
    const title = (nl === -1 ? parts[i] : parts[i].slice(0, nl)).trim();
    const body = (nl === -1 ? "" : parts[i].slice(nl + 1)).trim();
    if (!title || !body) continue;
    const id = title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || `sec-${i}`;
    sections.push({ id, title, html: mdToHtml(body) });
  }
  return sections;
}

function findManifest(repoRoot: string): Record<string, any> {
  const ccDir = resolve(repoRoot, "custom_components");
  if (!existsSync(ccDir)) return {};
  for (const dir of readdirSync(ccDir, { withFileTypes: true })) {
    if (!dir.isDirectory()) continue;
    const mPath = resolve(ccDir, dir.name, "manifest.json");
    if (existsSync(mPath)) {
      try {
        return JSON.parse(readFileSync(mPath, "utf-8"));
      } catch {
        return {};
      }
    }
  }
  return {};
}

function extractGithubRepo(url?: string): string {
  const m = String(url || "").match(/github\.com\/([^/]+\/[^/#?]+)/i);
  return m ? m[1].replace(/\.git$/, "") : "";
}

function extractLicense(repoRoot: string): string {
  const licPath = resolve(repoRoot, "LICENSE");
  if (!existsSync(licPath)) return "See repository LICENSE";
  const head = readFileSync(licPath, "utf-8").slice(0, 400);
  if (head.includes("MIT License")) return "MIT";
  if (head.includes("Apache License")) return "Apache-2.0";
  if (head.includes("GNU GENERAL PUBLIC LICENSE")) return "GPL-3.0";
  return head.split("\n")[0]?.trim() || "Custom License";
}

function extractCredits(repoRoot: string): string[] {
  const credits: string[] = [];
  const notices = resolve(repoRoot, "THIRD_PARTY_NOTICES.md");
  if (existsSync(notices)) {
    const txt = readFileSync(notices, "utf-8");
    for (const line of txt.split("\n")) {
      const m = line.match(/^[-*]\s+\*{0,2}([^*:[\]]+)/);
      if (m) credits.push(m[1].trim());
    }
  }
  return credits.slice(0, 12);
}

/**
 * Vite plugin providing `virtual:ha-repo-meta` from repo root metadata at build time.
 */
export function haRepoMetaPlugin(frontendDir = process.cwd()): Plugin {
  const virtualId = "virtual:ha-repo-meta";
  const resolvedId = "\0" + virtualId;

  return {
    name: "ha-repo-meta",
    resolveId(id) {
      if (id === virtualId) return resolvedId;
    },
    load(id) {
      if (id !== resolvedId) return;
      const repoRoot = resolve(frontendDir, "..");
      const manifest = findManifest(repoRoot);
      const readmePath = resolve(repoRoot, "README.md");
      const readmeTxt = existsSync(readmePath) ? readFileSync(readmePath, "utf-8") : "";
      const docUrl = String(manifest.documentation || "");
      const issueUrl = String(manifest.issue_tracker || (docUrl ? `${docUrl.replace(/\/$/, "")}/issues` : ""));
      const meta: HaRepoMeta = {
        name: String(manifest.name || "Home Assistant Integration"),
        domain: String(manifest.domain || "integration"),
        version: String(manifest.version || "0.0.0"),
        githubRepo: extractGithubRepo(docUrl || issueUrl),
        documentation: docUrl,
        issueTracker: issueUrl,
        codeowners: Array.isArray(manifest.codeowners) ? manifest.codeowners.map(String) : [],
        license: extractLicense(repoRoot),
        credits: extractCredits(repoRoot),
        readmeSections: parseReadmeSections(readmeTxt),
      };
      return `export default ${JSON.stringify(meta)};`;
    },
  };
}
