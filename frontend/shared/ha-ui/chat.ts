import { css, html, nothing, type TemplateResult } from "lit";
import { haMarkdownStyles, renderRichMarkdown } from "./markdown";
import { renderEmptyState, renderStatusPill } from "./primitives";

export interface HaChatStep {
  title: string;
  status: "pending" | "in_progress" | "done" | "skipped" | "failed";
}

export interface HaChatToolCall {
  name: string;
  summary?: string;
  status?: "running" | "done" | "error";
}

export interface HaChatMessage {
  id: string;
  role: "user" | "assistant" | "system";
  author?: string;
  text: string;
  timestamp?: string;
  status?: "sending" | "sent" | "error" | "streaming";
  meta?: string;
  steps?: HaChatStep[];
  toolGroup?: HaChatToolCall[];
  reasoning?: string;
  diff?: string;
  quickReplies?: string[];
  attachments?: Array<{ name: string; kind?: string }>;
}

export interface HaChatComposerOptions {
  value: string;
  placeholder?: string;
  disabled?: boolean;
  sending?: boolean;
  sendLabel?: string;
  voiceEnabled?: boolean;
  listening?: boolean;
  onToggleVoice?: () => void;
  onInput: (val: string) => void;
  onSend: () => void;
  onQuickReply?: (choice: string) => void;
}

export interface HaChatSessionItem {
  id: string;
  title: string;
  subtitle?: string;
  meta?: string;
  badge?: string;
  unread?: number;
  pinned?: boolean;
}

export interface HaChatMasterDetailOptions {
  sessions: ReadonlyArray<HaChatSessionItem>;
  activeSessionId: string;
  messages: ReadonlyArray<HaChatMessage>;
  composer: HaChatComposerOptions;
  sidebarTitle?: string;
  searchValue?: string;
  onSearch?: (value: string) => void;
  onSelectSession: (id: string) => void;
  onNewSession?: () => void;
  headerTitle?: string;
  headerSubtitle?: string;
  headerActions?: TemplateResult;
  emptyTitle?: string;
  emptySubtitle?: string;
  loading?: boolean;
  onQuickReply?: (choice: string) => void;
  urlParamKey?: string;
  mobileShowDetail?: boolean;
  onMobileBack?: () => void;
}

export const haChatStyles = [
  haMarkdownStyles,
  css`
    .ha-chat-shell {
      display: flex;
      flex-direction: column;
      gap: 12px;
    }
    .ha-chat-master-detail {
      display: grid;
      grid-template-columns: 300px minmax(0, 1fr);
      min-height: min(68dvh, 720px);
      height: min(72dvh, 760px);
      border-radius: 18px;
      overflow: hidden;
      border: 1px solid var(--ha-ui-glass-border);
      background: var(--ha-ui-glass-bg);
      backdrop-filter: var(--ha-ui-glass-blur);
      -webkit-backdrop-filter: var(--ha-ui-glass-blur);
    }
    .ha-chat-sidebar {
      display: flex;
      flex-direction: column;
      border-right: 1px solid var(--ha-ui-glass-border);
      background: var(--surface-1, var(--ha-ui-glass-bg));
      min-height: 0;
    }
    .ha-chat-sidebar-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      padding: 12px 14px;
      border-bottom: 1px solid var(--ha-ui-glass-border);
    }
    .ha-chat-sidebar-search {
      padding: 8px 10px;
      border-bottom: 1px solid var(--ha-ui-glass-border);
    }
    .ha-chat-sidebar-search input {
      width: 100%;
      box-sizing: border-box;
      border-radius: 10px;
      border: 1px solid var(--ha-ui-glass-border);
      background: var(--surface-2, rgba(255, 255, 255, 0.04));
      color: var(--primary-text-color);
      padding: 7px 10px;
      font: inherit;
      font-size: 0.82rem;
      outline: none;
    }
    .ha-chat-session-list {
      flex: 1 1 auto;
      overflow-y: auto;
      display: flex;
      flex-direction: column;
      padding: 6px;
      gap: 4px;
    }
    .ha-chat-session-item {
      display: flex;
      flex-direction: column;
      gap: 2px;
      width: 100%;
      text-align: left;
      padding: 9px 11px;
      border-radius: 12px;
      border: 1px solid transparent;
      background: transparent;
      color: var(--primary-text-color);
      cursor: pointer;
      transition: background 140ms ease, border-color 140ms ease;
    }
    .ha-chat-session-item:hover {
      background: var(--surface-2, rgba(255, 255, 255, 0.05));
    }
    .ha-chat-session-item.active {
      background: color-mix(in srgb, var(--accent) 16%, var(--ha-ui-glass-elevated));
      border-color: color-mix(in srgb, var(--accent) 34%, var(--ha-ui-glass-border));
    }
    .ha-chat-session-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
    }
    .ha-chat-session-title {
      font-size: 0.86rem;
      font-weight: 600;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .ha-chat-session-sub {
      font-size: 0.74rem;
      color: var(--muted);
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .ha-chat-detail {
      display: flex;
      flex-direction: column;
      min-width: 0;
      min-height: 0;
    }
    .ha-chat-detail-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      padding: 11px 14px;
      border-bottom: 1px solid var(--ha-ui-glass-border);
      background: var(--ha-ui-glass-elevated);
    }
    .ha-chat-detail-body {
      flex: 1 1 auto;
      overflow-y: auto;
      padding: 12px 14px;
      min-height: 0;
    }
    .ha-chat-detail-foot {
      padding: 10px 12px;
      border-top: 1px solid var(--ha-ui-glass-border);
    }
    .ha-chat-back-btn {
      display: none;
    }
    @media (max-width: 780px) {
      .ha-chat-master-detail {
        grid-template-columns: 1fr;
        height: calc(100dvh - 180px - env(safe-area-inset-bottom, 0px));
        min-height: 420px;
      }
      .ha-chat-master-detail.show-detail .ha-chat-sidebar {
        display: none;
      }
      .ha-chat-master-detail:not(.show-detail) .ha-chat-detail {
        display: none;
      }
      .ha-chat-back-btn {
        display: inline-flex;
      }
    }
    .ha-chat-feed {
      display: flex;
      flex-direction: column;
      gap: 10px;
      max-height: 58vh;
      overflow-y: auto;
      padding: 4px 2px;
    }
    .ha-chat-detail-body .ha-chat-feed {
      max-height: none;
      height: 100%;
    }
    .ha-chat-msg {
      max-width: min(88%, 680px);
      padding: 11px 14px;
      border-radius: 16px;
      border: 1px solid var(--ha-ui-glass-border);
      background: var(--ha-ui-glass-bg);
      backdrop-filter: var(--ha-ui-glass-blur);
      -webkit-backdrop-filter: var(--ha-ui-glass-blur);
      animation: ha-tab-enter 220ms var(--ha-ui-spring) both;
    }
    .ha-chat-msg.user {
      align-self: flex-end;
      background: color-mix(in srgb, var(--accent) 18%, var(--ha-ui-glass-elevated));
      border-color: color-mix(in srgb, var(--accent) 34%, var(--ha-ui-glass-border));
      border-bottom-right-radius: 5px;
    }
    .ha-chat-msg.assistant {
      align-self: flex-start;
      border-bottom-left-radius: 5px;
    }
    .ha-chat-msg.system {
      align-self: center;
      max-width: 100%;
      font-size: 0.8rem;
      color: var(--muted);
    }
    .ha-chat-meta {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      font-size: 0.72rem;
      color: var(--muted);
      margin-bottom: 5px;
    }
    .ha-chat-time {
      font-size: 0.68rem;
      color: var(--muted);
      text-align: right;
      margin-top: 5px;
      opacity: 0.78;
    }
    .ha-steps-card,
    .ha-tool-group {
      margin-top: 8px;
      padding: 8px 10px;
      border-radius: 12px;
      background: var(--surface-2);
      border: 1px solid var(--ha-ui-glass-border);
      font-size: 0.8rem;
    }
    .ha-step-row {
      display: flex;
      align-items: center;
      gap: 7px;
      padding: 3px 0;
    }
    .ha-diff-block {
      margin-top: 8px;
      padding: 8px 10px;
      border-radius: 10px;
      background: rgba(0, 0, 0, 0.25);
      border: 1px solid var(--ha-ui-glass-border);
      font-family: var(--paper-font-code_-_font-family, ui-monospace, monospace);
      font-size: 0.76rem;
      white-space: pre-wrap;
      overflow-x: auto;
    }
    .ha-quick-replies {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      margin-top: 8px;
    }
    .ha-chat-composer {
      display: flex;
      gap: 8px;
      align-items: flex-end;
      padding: 8px;
      border-radius: 16px;
      background: var(--ha-ui-glass-elevated);
      border: 1px solid var(--ha-ui-glass-border);
      backdrop-filter: var(--ha-ui-glass-blur);
      -webkit-backdrop-filter: var(--ha-ui-glass-blur);
    }
    .ha-chat-input {
      flex: 1 1 auto;
      min-height: 40px;
      max-height: 150px;
      resize: vertical;
      border: none;
      background: transparent;
      color: var(--primary-text-color);
      font: inherit;
      font-size: 0.88rem;
      padding: 6px 8px;
      outline: none;
    }
  `,
];

/** Render a glassmorphic chat/timeline feed (Markdown, Steps, Tool Groups, Quick Replies). */
export function renderChatThread(
  messages: ReadonlyArray<HaChatMessage>,
  emptyTitle = "No messages yet",
  emptySubtitle = "Send a message or prompt to start.",
  onQuickReply?: (choice: string) => void,
): TemplateResult {
  if (!messages.length) {
    return renderEmptyState({ title: emptyTitle, subtitle: emptySubtitle });
  }
  return html`
    <div class="ha-chat-feed" role="log" aria-live="polite">
      ${messages.map((m) => {
        const doneSteps = (m.steps ?? []).filter((s) => s.status === "done").length;
        return html`
          <div class="ha-chat-msg ${m.role}">
            <div class="ha-chat-meta">
              <span>${m.author ?? (m.role === "user" ? "You" : m.role === "assistant" ? "Agent" : "System")}</span>
              <span style="display:inline-flex;align-items:center;gap:6px">
                ${m.status && m.status !== "sent"
                  ? renderStatusPill(
                      m.status,
                      m.status === "error" ? "neg" : m.status === "streaming" ? "accent" : "warn",
                    )
                  : nothing}
              </span>
            </div>
            ${m.attachments?.length
              ? html`
                  <div style="display:flex;flex-wrap:wrap;gap:4px;margin-bottom:6px">
                    ${m.attachments.map((a) => renderStatusPill(`📎 ${a.name}`, "neutral"))}
                  </div>
                `
              : nothing}
            ${m.reasoning
              ? html`
                  <details class="ha-tool-group" style="margin-top:0;margin-bottom:8px">
                    <summary style="cursor:pointer;font-weight:600;color:var(--muted)">Reasoning</summary>
                    <div style="margin-top:6px;white-space:pre-wrap;color:var(--muted)">${m.reasoning}</div>
                  </details>
                `
              : nothing}
            ${m.role === "assistant" ? renderRichMarkdown(m.text) : html`<div style="white-space:pre-wrap;word-break:break-word;font-size:0.88rem;line-height:1.48">${m.text}</div>`}
            ${m.steps?.length
              ? html`
                  <div class="ha-steps-card">
                    <div style="display:flex;justify-content:space-between;font-weight:600;margin-bottom:4px">
                      <span>Steps</span>
                      <span>${doneSteps}/${m.steps.length}</span>
                    </div>
                    ${m.steps.map(
                      (s) => html`
                        <div class="ha-step-row">
                          <span>${s.status === "done" ? "✓" : s.status === "in_progress" ? "●" : s.status === "failed" ? "✕" : "○"}</span>
                          <span>${s.title}</span>
                        </div>
                      `,
                    )}
                  </div>
                `
              : nothing}
            ${m.toolGroup?.length
              ? html`
                  <details class="ha-tool-group">
                    <summary style="cursor:pointer;font-weight:600">
                      Operations (${m.toolGroup.length})
                    </summary>
                    <div style="margin-top:6px;display:flex;flex-direction:column;gap:4px">
                      ${m.toolGroup.map(
                        (t) => html`
                          <div style="display:flex;justify-content:space-between;gap:8px">
                            <span>${t.name}${t.summary ? ` · ${t.summary}` : ""}</span>
                            ${t.status ? renderStatusPill(t.status, t.status === "error" ? "neg" : t.status === "done" ? "pos" : "accent") : nothing}
                          </div>
                        `,
                      )}
                    </div>
                  </details>
                `
              : nothing}
            ${m.diff ? html`<pre class="ha-diff-block">${m.diff}</pre>` : nothing}
            ${m.quickReplies?.length && onQuickReply
              ? html`
                  <div class="ha-quick-replies">
                    ${m.quickReplies.map(
                      (q) => html`<button class="ha-ui-btn" style="padding:5px 10px;font-size:0.78rem" @click=${() => onQuickReply(q)}>${q}</button>`,
                    )}
                  </div>
                `
              : nothing}
            ${m.meta ? html`<div style="font-size:0.74rem;color:var(--muted);margin-top:4px">${m.meta}</div>` : nothing}
            ${m.timestamp ? html`<div class="ha-chat-time">${m.timestamp}</div>` : nothing}
          </div>
        `;
      })}
    </div>
  `;
}

/** Sync a chat selection query parameter via history.replaceState without reloading. */
export function syncChatUrlParam(key: string, value: string): void {
  try {
    const url = new URL(globalThis.window.location.href);
    if (!value) url.searchParams.delete(key);
    else url.searchParams.set(key, value);
    globalThis.window.history.replaceState({}, "", url.toString());
  } catch {
    // History API unavailable in restricted contexts
  }
}

/** Auto-scroll a feed element only when the user is already near the bottom. */
export function smartScrollToBottom(el: HTMLElement | null | undefined, thresholdPx = 80): void {
  if (!el) return;
  const distFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
  if (distFromBottom <= thresholdPx) {
    el.scrollTop = el.scrollHeight;
  }
}

/** Render a WhatsApp-parity 2-column responsive master/detail chat workspace. */
export function renderChatMasterDetail(opts: HaChatMasterDetailOptions): TemplateResult {
  const showDetail = opts.mobileShowDetail ?? Boolean(opts.activeSessionId);
  const handleSelect = (id: string) => {
    if (opts.urlParamKey) syncChatUrlParam(opts.urlParamKey, id);
    opts.onSelectSession(id);
  };
  return html`
    <div class="ha-chat-master-detail ${showDetail ? "show-detail" : ""}">
      <aside class="ha-chat-sidebar" aria-label=${opts.sidebarTitle ?? "Conversations"}>
        <div class="ha-chat-sidebar-head">
          <strong style="font-size:0.9rem">${opts.sidebarTitle ?? "Chats"}</strong>
          ${opts.onNewSession
            ? html`<button type="button" class="ha-ui-btn" style="padding:4px 10px;font-size:0.76rem" @click=${opts.onNewSession}>+ New</button>`
            : nothing}
        </div>
        ${opts.onSearch
          ? html`
              <div class="ha-chat-sidebar-search">
                <input
                  type="search"
                  .value=${opts.searchValue ?? ""}
                  placeholder="Search chats..."
                  @input=${(e: Event) => opts.onSearch?.((e.target as HTMLInputElement).value)}
                />
              </div>
            `
          : nothing}
        <div class="ha-chat-session-list">
          ${opts.sessions.length
            ? opts.sessions.map(
                (s) => html`
                  <button
                    type="button"
                    class="ha-chat-session-item ${s.id === opts.activeSessionId ? "active" : ""}"
                    @click=${() => handleSelect(s.id)}
                  >
                    <div class="ha-chat-session-row">
                      <span class="ha-chat-session-title">${s.pinned ? "📌 " : ""}${s.title}</span>
                      ${s.meta ? html`<span style="font-size:0.68rem;color:var(--muted);flex-shrink:0">${s.meta}</span>` : nothing}
                    </div>
                    <div class="ha-chat-session-row">
                      <span class="ha-chat-session-sub">${s.subtitle ?? ""}</span>
                      ${s.badge ? renderStatusPill(s.badge, "accent") : nothing}
                      ${s.unread && s.unread > 0 ? renderStatusPill(String(s.unread), "pos") : nothing}
                    </div>
                  </button>
                `,
              )
            : renderEmptyState({
                title: opts.loading ? "Loading chats..." : "No chats yet",
                subtitle: opts.loading ? "Fetching conversations in background." : "Start a new conversation.",
              })}
        </div>
      </aside>
      <section class="ha-chat-detail">
        <div class="ha-chat-detail-head">
          <div style="display:flex;align-items:center;gap:8px;min-width:0">
            ${opts.onMobileBack
              ? html`<button type="button" class="ha-ui-btn ha-chat-back-btn" style="padding:4px 8px;font-size:0.78rem" @click=${opts.onMobileBack}>←</button>`
              : nothing}
            <div style="min-width:0">
              <div style="font-weight:600;font-size:0.92rem;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${opts.headerTitle ?? "Select a chat"}</div>
              ${opts.headerSubtitle
                ? html`<div style="font-size:0.72rem;color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${opts.headerSubtitle}</div>`
                : nothing}
            </div>
          </div>
          ${opts.headerActions ? html`<div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">${opts.headerActions}</div>` : nothing}
        </div>
        <div class="ha-chat-detail-body">
          ${renderChatThread(
            opts.messages,
            opts.emptyTitle ?? "No messages yet",
            opts.emptySubtitle ?? "Send a message or prompt to start.",
            opts.onQuickReply,
          )}
        </div>
        <div class="ha-chat-detail-foot">
          ${renderChatComposer(opts.composer)}
        </div>
      </section>
    </div>
  `;
}

/** Render a pill-styled chat prompt composer with Enter-to-send & optional voice toggle. */
export function renderChatComposer(opts: HaChatComposerOptions): TemplateResult {
  return html`
    <div class="ha-chat-composer">
      ${opts.voiceEnabled && opts.onToggleVoice
        ? html`
            <button
              type="button"
              class="ha-icon-btn ${opts.listening ? "active" : ""}"
              title=${opts.listening ? "Stop voice dictation" : "Voice dictation"}
              aria-label="Voice dictation"
              @click=${opts.onToggleVoice}
            >
              <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                <path d="M12 14c1.66 0 3-1.34 3-3V5c0-1.66-1.34-3-3-3S9 3.34 9 5v6c0 1.66 1.34 3 3 3zm5.91-3c-.49 0-.9.36-.98.85C16.52 14.2 14.47 16 12 16s-4.52-1.8-4.93-4.15c-.08-.49-.49-.85-.98-.85-.61 0-1.09.54-1 1.14.49 3 2.89 5.35 5.91 5.78V20c0 .55.45 1 1 1s1-.45 1-1v-2.08c3.02-.43 5.42-2.78 5.91-5.78.1-.6-.39-1.14-1-1.14z"/>
              </svg>
            </button>
          `
        : nothing}
      <textarea
        class="ha-chat-input"
        rows="1"
        .value=${opts.value}
        ?disabled=${Boolean(opts.disabled || opts.sending)}
        placeholder=${opts.placeholder ?? "Type a message..."}
        @input=${(e: Event) => opts.onInput((e.target as HTMLTextAreaElement).value)}
        @keydown=${(e: KeyboardEvent) => {
          if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            if (opts.value.trim() && !opts.disabled && !opts.sending) opts.onSend();
          }
        }}
      ></textarea>
      <button
        class="ha-ui-btn primary"
        ?disabled=${Boolean(opts.disabled || opts.sending || !opts.value.trim())}
        @click=${opts.onSend}
      >
        ${opts.sending ? "..." : opts.sendLabel ?? "Send"}
      </button>
    </div>
  `;
}
