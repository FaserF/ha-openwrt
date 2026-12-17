import { existsSync, readdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import type { Plugin } from "vite";

export interface ReadmeSection {
  id: string;
  title: string;
  html: string;
}

export interface HaSubpageConfig {
  enabled: boolean;
  id: string;
  label: string;
}

export interface HaPanelConfig {
  showInSidebar: boolean;
  startTab: "overview" | "custom" | "settings" | "about";
  overviewMode: "default" | "subpage" | "disabled";
  customSubpage: HaSubpageConfig;
  title: string;
  icon: string;
}

export interface HaStepDoc {
  title?: string;
  description?: string;
  data: Record<string, string>;
  dataDescriptions: Record<string, string>;
}

export interface HaFieldDocs {
  steps: Record<string, HaStepDoc>;
  flatLabels: Record<string, string>;
  flatDescriptions: Record<string, string>;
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
  readmeConfigSectionId: string;
  panelConfig: HaPanelConfig;
  fieldDocs: HaFieldDocs;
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

function detectConfigSectionId(sections: ReadmeSection[]): string {
  const match = sections.find((s) =>
    /^(config|configuration|options|settings|setup|usage)/i.test(s.id) ||
    /(configuration|options|settings|setup)/i.test(s.title),
  );
  return match?.id ?? sections[0]?.id ?? "overview";
}

function findIntegrationDir(repoRoot: string): string | null {
  const ccDir = resolve(repoRoot, "custom_components");
  if (!existsSync(ccDir)) return null;
  for (const dir of readdirSync(ccDir, { withFileTypes: true })) {
    if (!dir.isDirectory()) continue;
    if (existsSync(resolve(ccDir, dir.name, "manifest.json"))) {
      return resolve(ccDir, dir.name);
    }
  }
  return null;
}

function readJsonSafe(path: string): Record<string, any> {
  if (!existsSync(path)) return {};
  try {
    return JSON.parse(readFileSync(path, "utf-8"));
  } catch {
    return {};
  }
}

function extractFieldDocs(compDir: string | null): HaFieldDocs {
  const empty: HaFieldDocs = { steps: {}, flatLabels: {}, flatDescriptions: {} };
  if (!compDir) return empty;
  const sources = [
    readJsonSafe(resolve(compDir, "strings.json")),
    readJsonSafe(resolve(compDir, "translations", "en.json")),
  ];
  for (const src of sources) {
    for (const flowKey of ["config", "options"] as const) {
      const steps = src?.[flowKey]?.step;
      if (!steps || typeof steps !== "object") continue;
      for (const [stepId, stepObj] of Object.entries<any>(steps)) {
        if (!stepObj || typeof stepObj !== "object") continue;
        const existing = empty.steps[stepId] ?? { data: {}, dataDescriptions: {} };
        if (typeof stepObj.title === "string") existing.title = stepObj.title;
        if (typeof stepObj.description === "string") existing.description = stepObj.description;
        if (stepObj.data && typeof stepObj.data === "object") {
          for (const [k, v] of Object.entries<any>(stepObj.data)) {
            if (typeof v === "string") {
              existing.data[k] = v;
              empty.flatLabels[k] = v;
            }
          }
        }
        if (stepObj.data_description && typeof stepObj.data_description === "object") {
          for (const [k, v] of Object.entries<any>(stepObj.data_description)) {
            if (typeof v === "string") {
              existing.dataDescriptions[k] = v;
              empty.flatDescriptions[k] = v;
            }
          }
        }
        empty.steps[stepId] = existing;
      }
    }
  }
  return empty;
}

function parsePanelConfig(repoRoot: string, defaultTitle: string): HaPanelConfig {
  const defaults: HaPanelConfig = {
    showInSidebar: false,
    startTab: "overview",
    overviewMode: "default",
    customSubpage: { enabled: true, id: "custom", label: "Details" },
    title: defaultTitle,
    icon: "mdi:puzzle",
  };
  const cfgPath = resolve(repoRoot, ".github", "repo-config.yml");
  if (!existsSync(cfgPath)) return defaults;
  const txt = readFileSync(cfgPath, "utf-8");
  const getVal = (key: string): string | undefined => {
    const m = txt.match(new RegExp(`^[ \\t]+${key}:[ \\t]*["']?([^"'#\\r\\n]+)["']?`, "m"));
    return m?.[1]?.trim();
  };
  const sidebar = getVal("show_in_sidebar");
  if (sidebar === "true") defaults.showInSidebar = true;
  if (sidebar === "false") defaults.showInSidebar = false;

  const overviewMode = getVal("overview_mode");
  if (overviewMode === "default" || overviewMode === "subpage" || overviewMode === "disabled") {
    defaults.overviewMode = overviewMode;
  }
  const startTab = getVal("start_tab");
  if (startTab === "overview" || startTab === "custom" || startTab === "settings" || startTab === "about") {
    defaults.startTab = startTab;
  }
  if (defaults.overviewMode === "disabled" && defaults.startTab === "overview") {
    defaults.startTab = "custom";
  }
  if (defaults.overviewMode === "subpage" && defaults.startTab === "overview") {
    defaults.startTab = "custom";
  }
  const title = getVal("title");
  if (title && txt.includes("panel:")) defaults.title = title;
  const icon = getVal("icon");
  if (icon) defaults.icon = icon;

  const subSection = txt.match(/custom_subpage:\s*\r?\n((?:[ \t]+.+\r?\n?)*)/);
  if (subSection) {
    const block = subSection[1];
    const subEnabled = block.match(/enabled:\s*(true|false)/)?.[1];
    if (subEnabled === "false") defaults.customSubpage.enabled = false;
    const subId = block.match(/id:\s*["']?([^"'#\r\n]+)["']?/)?.[1]?.trim();
    if (subId) defaults.customSubpage.id = subId;
    const subLabel = block.match(/label:\s*["']?([^"'#\r\n]+)["']?/)?.[1]?.trim();
    if (subLabel) defaults.customSubpage.label = subLabel;
  }
  return defaults;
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
      const compDir = findIntegrationDir(repoRoot);
      const manifest = compDir ? readJsonSafe(resolve(compDir, "manifest.json")) : {};
      const readmePath = resolve(repoRoot, "README.md");
      const readmeTxt = existsSync(readmePath) ? readFileSync(readmePath, "utf-8") : "";
      const docUrl = String(manifest.documentation || "");
      const issueUrl = String(manifest.issue_tracker || (docUrl ? `${docUrl.replace(/\/$/, "")}/issues` : ""));
      const name = String(manifest.name || "Home Assistant Integration");
      const readmeSections = parseReadmeSections(readmeTxt);
      const meta: HaRepoMeta = {
        name,
        domain: String(manifest.domain || "integration"),
        version: String(manifest.version || "0.0.0"),
        githubRepo: extractGithubRepo(docUrl || issueUrl),
        documentation: docUrl,
        issueTracker: issueUrl,
        codeowners: Array.isArray(manifest.codeowners) ? manifest.codeowners.map(String) : [],
        license: extractLicense(repoRoot),
        credits: extractCredits(repoRoot),
        readmeSections,
        readmeConfigSectionId: detectConfigSectionId(readmeSections),
        panelConfig: parsePanelConfig(repoRoot, name),
        fieldDocs: extractFieldDocs(compDir),
      };
      return `export default ${JSON.stringify(meta)};`;
    },
  };
}
