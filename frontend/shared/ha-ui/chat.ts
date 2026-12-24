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
  onCancel?: () => void;
  cancelling?: boolean;
  onQuickReply?: (choice: string) => void;
  toolbar?: TemplateResult;
}

export interface HaChatSessionItem {
  id: string;
  title: string;
  subtitle?: string;
  meta?: string;
  badge?: string;
  unread?: number;
  pinned?: boolean;
  /** Optional grouping key (project/workspace for AI agents, folder/label for WhatsApp). */
  group?: string;
  /** Optional message/step count for display or empty-chat filtering. */
  stepCount?: number;
  /** True when the session is archived/read-only (no live actions). */
  readOnly?: boolean;
  /** Optional origin tag (e.g. "cli", "acp", "whatsapp"). */
  source?: string;
  /** Optional short initials for avatar rendering (shared with WhatsApp parity). */
  avatarText?: string;
  /** Optional presence dot for WhatsApp contacts / live sessions. */
  online?: boolean;
}

export interface HaChatMasterDetailOptions {
  sessions: ReadonlyArray<HaChatSessionItem>;
  activeSessionId: string;
  messages: ReadonlyArray<HaChatMessage>;
  composer: HaChatComposerOptions;
  sidebarTitle?: string;
  searchValue?: string;
  searchPlaceholder?: string;
  searchMeta?: string;
  sidebarFilters?: TemplateResult;
  groupByProject?: boolean;
  collapsedGroups?: ReadonlySet<string> | ReadonlyArray<string>;
  onToggleGroup?: (group: string) => void;
  showAvatar?: boolean;
  onSearch?: (value: string) => void;
  onSelectSession: (id: string) => void;
  onNewSession?: () => void;
  onPinSession?: (id: string, nextPinned: boolean) => void;
  onRenameSession?: (id: string, currentTitle: string) => void;
  onDeleteSession?: (id: string) => void;
  headerTitle?: string;
  headerSubtitle?: string;
  headerActions?: TemplateResult;
  readOnlyBanner?: TemplateResult | string;
  emptyTitle?: string;
  emptySubtitle?: string;
  loading?: boolean;
  loadingHistory?: boolean;
  hasMoreHistory?: boolean;
  onLoadOlder?: () => void;
  onQuickReply?: (choice: string) => void;
  urlParamKey?: string;
  mobileShowDetail?: boolean;
  onMobileBack?: () => void;
}

function isGroupCollapsed(
  collapsed: ReadonlySet<string> | ReadonlyArray<string> | undefined,
  group: string,
): boolean {
  if (!collapsed) return false;
  return collapsed instanceof Set ? collapsed.has(group) : (collapsed as ReadonlyArray<string>).includes(group);
}

function initialsOf(title: string): string {
  const parts = title.trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return "?";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0] ?? ""}${parts[1][0] ?? ""}`.toUpperCase();
}

function renderSessionRow(
  s: HaChatSessionItem,
  opts: HaChatMasterDetailOptions,
  handleSelect: (id: string) => void,
): TemplateResult {
  const hasActions =
    !s.readOnly && Boolean(opts.onPinSession || opts.onRenameSession || opts.onDeleteSession);
  return html`
    <div class="ha-chat-session-wrap ${s.id === opts.activeSessionId ? "active" : ""}">
      <button
        type="button"
        class="ha-chat-session-item"
        @click=${() => handleSelect(s.id)}
      >
        ${opts.showAvatar
          ? html`
              <span class="ha-chat-avatar" aria-hidden="true">
                ${s.avatarText || initialsOf(s.title)}
                ${s.online ? html`<span class="ha-chat-avatar-dot"></span>` : nothing}
              </span>
            `
          : nothing}
        <span class="ha-chat-session-content">
          <span class="ha-chat-session-row">
            <span class="ha-chat-session-title" title=${s.title}>
              ${s.pinned ? "📌 " : ""}${s.title}
            </span>
            ${s.meta ? html`<span style="font-size:0.68rem;color:var(--muted);flex-shrink:0">${s.meta}</span>` : nothing}
          </span>
          <span class="ha-chat-session-row">
            <span class="ha-chat-session-sub">${s.subtitle ?? ""}</span>
            <span style="display:inline-flex;align-items:center;gap:4px;flex-shrink:0">
              ${s.badge ? renderStatusPill(s.badge, "accent") : nothing}
              ${s.readOnly ? renderStatusPill("RO", "neutral") : nothing}
              ${s.unread && s.unread > 0 ? renderStatusPill(String(s.unread), "pos") : nothing}
            </span>
          </span>
        </span>
      </button>
      ${hasActions
        ? html`
            <div class="ha-chat-session-actions" @click=${(e: Event) => e.stopPropagation()}>
              ${opts.onPinSession
                ? html`
                    <button
                      type="button"
                      class="ha-chat-mini-btn"
                      title=${s.pinned ? "Unpin" : "Pin"}
                      aria-label=${s.pinned ? "Unpin chat" : "Pin chat"}
                      @click=${() => opts.onPinSession?.(s.id, !s.pinned)}
                    >📌</button>
                  `
                : nothing}
              ${opts.onRenameSession
                ? html`
                    <button
                      type="button"
                      class="ha-chat-mini-btn"
                      title="Rename"
                      aria-label="Rename chat"
                      @click=${() => opts.onRenameSession?.(s.id, s.title)}
                    >✎</button>
                  `
                : nothing}
              ${opts.onDeleteSession
                ? html`
                    <button
                      type="button"
                      class="ha-chat-mini-btn danger"
                      title="Delete"
                      aria-label="Delete chat"
                      @click=${() => opts.onDeleteSession?.(s.id)}
                    >🗑</button>
                  `
                : nothing}
            </div>
          `
        : nothing}
    </div>
  `;
}

/** Render a glassmorphic chat/timeline feed (Markdown, Reasoning, Steps, Tool Groups, Streaming Cursor). */
export function renderChatThread(
  messages: ReadonlyArray<HaChatMessage>,
  emptyTitle = "No messages yet",
  emptySubtitle = "Send a message or prompt to start.",
  onQuickReply?: (choice: string) => void,
  opts?: { loading?: boolean; hasMore?: boolean; onLoadOlder?: () => void },
): TemplateResult {
  if (opts?.loading && !messages.length) {
    return renderEmptyState({ title: "Loading conversation…", subtitle: "Fetching message history." });
  }
  if (!messages.length) {
    return renderEmptyState({ title: emptyTitle, subtitle: emptySubtitle });
  }
  return html`
    <div class="ha-chat-feed" role="log" aria-live="polite">
      ${opts?.hasMore && opts?.onLoadOlder
        ? html`
            <div style="display:flex;justify-content:center;padding:4px 0">
              <button type="button" class="ha-ui-btn" style="padding:4px 12px;font-size:0.74rem" @click=${opts.onLoadOlder}>
                Load older messages
              </button>
            </div>
          `
        : nothing}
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
            ${m.role === "assistant"
              ? html`${renderRichMarkdown(m.text)}${m.status === "streaming" ? html`<span class="ha-stream-cursor" aria-hidden="true"></span>` : nothing}`
              : html`<div style="white-space:pre-wrap;word-break:break-word;font-size:0.88rem;line-height:1.48">${m.text}</div>`}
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

/** Shared WhatsApp- & Agent-parity 2-column responsive master/detail chat workspace. */
export function renderChatMasterDetail(opts: HaChatMasterDetailOptions): TemplateResult {
  const showDetail = opts.mobileShowDetail ?? Boolean(opts.activeSessionId);
  const handleSelect = (id: string) => {
    if (opts.urlParamKey) syncChatUrlParam(opts.urlParamKey, id);
    opts.onSelectSession(id);
  };

  let sessionListContent: TemplateResult;
  if (!opts.sessions.length) {
    sessionListContent = renderEmptyState({
      title: opts.loading ? "Loading chats..." : "No chats found",
      subtitle: opts.loading ? "Fetching conversations..." : "Start a new chat or adjust filters.",
    });
  } else if (opts.groupByProject) {
    const groups = new Map<string, HaChatSessionItem[]>();
    for (const s of opts.sessions) {
      const g = s.group || "General";
      const list = groups.get(g) ?? [];
      list.push(s);
      groups.set(g, list);
    }
    sessionListContent = html`
      ${Array.from(groups.entries()).map(([groupName, items]) => {
        const collapsed = isGroupCollapsed(opts.collapsedGroups, groupName);
        return html`
          <div class="ha-chat-group">
            <button
              type="button"
              class="ha-chat-group-head"
              aria-expanded=${!collapsed}
              @click=${() => opts.onToggleGroup?.(groupName)}
            >
              <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">
                ${collapsed ? "▸" : "▾"} ${groupName}
              </span>
              <span>${items.length}</span>
            </button>
            ${collapsed
              ? nothing
              : html`<div class="ha-chat-group-body">${items.map((s) => renderSessionRow(s, opts, handleSelect))}</div>`}
          </div>
        `;
      })}
    `;
  } else {
    sessionListContent = html`${opts.sessions.map((s) => renderSessionRow(s, opts, handleSelect))}`;
  }

  return html`
    <div class="ha-chat-master-detail ${showDetail ? "show-detail" : ""}">
      <aside class="ha-chat-sidebar" aria-label=${opts.sidebarTitle ?? "Conversations"}>
        <div class="ha-chat-sidebar-head">
          <strong style="font-size:0.9rem;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${opts.sidebarTitle ?? "Chats"}</strong>
          ${opts.onNewSession
            ? html`<button type="button" class="ha-ui-btn" style="padding:4px 10px;font-size:0.76rem;flex-shrink:0" @click=${opts.onNewSession}>+ New</button>`
            : nothing}
        </div>
        ${opts.onSearch || opts.sidebarFilters
          ? html`
              <div class="ha-chat-sidebar-search">
                ${opts.onSearch
                  ? html`
                      <input
                        type="search"
                        .value=${opts.searchValue ?? ""}
                        placeholder=${opts.searchPlaceholder ?? "Search chats..."}
                        @input=${(e: Event) => opts.onSearch?.((e.target as HTMLInputElement).value)}
                      />
                    `
                  : nothing}
                ${opts.sidebarFilters || opts.searchMeta
                  ? html`
                      <div class="ha-chat-sidebar-filters">
                        <div>${opts.sidebarFilters ?? nothing}</div>
                        ${opts.searchMeta ? html`<span>${opts.searchMeta}</span>` : nothing}
                      </div>
                    `
                  : nothing}
              </div>
            `
          : nothing}
        <div class="ha-chat-session-list">${sessionListContent}</div>
      </aside>
      <section class="ha-chat-detail">
        <div class="ha-chat-detail-head">
          <div style="display:flex;align-items:center;gap:8px;min-width:0;flex:1 1 180px">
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
        ${opts.readOnlyBanner
          ? html`<div class="ha-chat-readonly-bar">${opts.readOnlyBanner}</div>`
          : nothing}
        <div class="ha-chat-detail-body">
          ${renderChatThread(
            opts.messages,
            opts.emptyTitle ?? "No messages yet",
            opts.emptySubtitle ?? "Send a message or prompt to start.",
            opts.onQuickReply,
            {
              loading: opts.loadingHistory,
              hasMore: opts.hasMoreHistory,
              onLoadOlder: opts.onLoadOlder,
            },
          )}
        </div>
        <div class="ha-chat-detail-foot">
          ${opts.composer.toolbar ? html`<div class="ha-chat-toolbar">${opts.composer.toolbar}</div>` : nothing}
          ${renderChatComposer(opts.composer)}
        </div>
      </section>
    </div>
  `;
}

/** Render a pill-styled chat prompt composer with Enter-to-send, optional voice toggle, and streaming Cancel. */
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
        ?disabled=${Boolean(opts.disabled)}
        placeholder=${opts.placeholder ?? "Type a message..."}
        @input=${(e: Event) => opts.onInput((e.target as HTMLTextAreaElement).value)}
        @keydown=${(e: KeyboardEvent) => {
          if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            if (opts.value.trim() && !opts.disabled && !opts.sending) opts.onSend();
          }
        }}
      ></textarea>
      ${opts.sending && opts.onCancel
        ? html`
            <button type="button" class="ha-ui-btn" style="color:var(--neg)" ?disabled=${Boolean(opts.cancelling)} @click=${opts.onCancel}>
              ${opts.cancelling ? "Stopping…" : "Stop"}
            </button>
          `
        : html`
            <button type="button" class="ha-ui-btn primary" ?disabled=${Boolean(opts.disabled || opts.sending || !opts.value.trim())} @click=${opts.onSend}>
              ${opts.sending ? "..." : opts.sendLabel ?? "Send"}
            </button>
          `}
    </div>
  `;
}
