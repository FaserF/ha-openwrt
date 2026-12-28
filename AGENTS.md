# AGENTS.md — `FaserF/ha-openwrt`

> Generic engineering, Git safety, exception hygiene, UTF-8, `<= 500` line limits, Late-2026 toolchain standards,
> and bot identity (`faserf-hermes-agent[bot]`) live centrally in **[`faserf-agy-suite`](https://faserf.github.io/repo-template/docs/agy-suite/)**
> (installed from `FaserF/repo-template/packages/faserf-agy-suite`). Do not duplicate them here.

## 0. Output & Communication Contract

- Always reply in **English** (even if prompted in another language). Keep code/commits/PRs/logs English; preserve intentional i18n files.
- Keep responses **short, dense, and fluff-free** (no greetings, pleasantries, or recaps).
- **No `walkthrough.md` / walkthrough artifacts** unless explicitly requested; keep completion summaries brief in chat.
- **AI-read-optimized output:** Prefer compact bullets/KV, `path:line` refs, and exact commands/exit codes to save continuation tokens.
- **No redundant plan gates:** Ask remaining open questions once via `/grill-me` (`ask_question`), then execute immediately without a separate plan-approval pause.

## 1. Use `faserf-agy-suite` Features

- **Parallel / Hybrid Work & Audits (Token-Saving):** Always use `/swarm-review` (7+2 pillar audit, fix, CI/coverage & final-reviewer swarm) and `/fswarm` (native AGY `swarm` + OmniRoute, Paseo, Hermes & A2A; auto Zero-Host-Token DAG below 15% quota) whenever it meaningfully saves tokens or parallelizes non-trivial multi-module work.
- **Offloading & Delegation:** `/fleet` & `/delegate` (node routing), `/omniroute` (`auto/fast` log/doc triage), `/paseo` (async repo edits), `/ssh-remote` (unified SSH).
- **Knowledge & Preflight:** `/vector-memory` (recall prior solutions), `/prompt-playbooks` (interactive `/grill-me` flows), `/repo-template-preflight` (pre-push checks).
- **Context Providers:** `@suite`, `@fswarm`, `@fleet`, `@memory`, `@ssh`, `@omniroute` · **Settings UI:** `/suite-settings` · **Quota Fallback:** `/relay`.
- **MCPHub & `gh` CLI:** Route external MCP tools via MCPHub (`$smart`); use high-level `gh` subcommands (`gh pr`, `gh run`, `gh issue`).
- **Template SSoT (`v11`):** Reusable workflows `reusable-*.yml@v11`, design tokens `@faserf/tokens@11`, and `faserf-agy-suite` plugin.
- Public repo: never commit private domains, Tailscale IPs, user-home paths, or secrets.

## 2. Home Assistant Integration (2026.12+)

- `manifest.json`: include valid `categories` (1-3 slugs) and `connectivity` slugs (omit both for entity/system types).
- `hacs.json`: require `"homeassistant": "2026.12.0"` when using 2026.12+ APIs.
- Use `UpdateFailedUnreachable` only for network/timeout errors; keep `UpdateFailed` for unexpected/parse/rate-limit errors and `ConfigEntryAuthFailed` for auth.
- Define `ISSUE_KEYS_TO_REDACT` in `diagnostics.py` for sensitive repair issue placeholders. Wrap GitHub-only README sections in `<!-- ha-marketplace:exclude-start -->` / `<!-- ha-marketplace:exclude-end -->`.
- Use `/fswarm` or `/delegate` to run live `/config` and Supervisor checks on the `ha` node; verify with `ruff check` and `pytest`.

## 3. Fix & Push Plugin Bugs Upstream

- If you discover a bug, missing helper, or stale rule in `faserf-agy-suite` or `FaserF/repo-template`, **fix it upstream** in
  `FaserF/repo-template/packages/faserf-agy-suite`, verify with `pytest packages/faserf-agy-suite/tests` and
  `node packages/faserf-agy-suite/scripts/build-suite-ui.mjs --check`, and push to `main` (owner) or open a focused PR.
- Automated agent identity: [Hermes Agent GitHub App](https://github.com/apps/faserf-hermes-agent).
