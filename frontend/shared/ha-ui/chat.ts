import { html, nothing, type TemplateResult } from "lit";
import { haChatStyles, smartScrollToBottom, syncChatUrlParam } from "./chat-styles";
import { renderRichMarkdown } from "./markdown";
import { renderEmptyState, renderStatusPill } from "./primitives";

export { haChatStyles, smartScrollToBottom, syncChatUrlParam };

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
