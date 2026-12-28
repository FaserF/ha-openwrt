import { html, nothing, type TemplateResult } from "lit";
import { haChatStyles, smartScrollToBottom, syncChatUrlParam } from "./chat-styles";
import { renderChatComposer, renderChatThread } from "./chat-thread";
import {
  initialsOf,
  isGroupCollapsed,
  type HaChatComposerOptions,
  type HaChatMasterDetailOptions,
  type HaChatMessage,
  type HaChatSessionItem,
  type HaChatStep,
  type HaChatToolCall,
} from "./chat-types";
import { renderEmptyState, renderStatusPill } from "./primitives";

export {
  haChatStyles,
  renderChatComposer,
  renderChatThread,
  smartScrollToBottom,
  syncChatUrlParam,
  type HaChatComposerOptions,
  type HaChatMasterDetailOptions,
  type HaChatMessage,
  type HaChatSessionItem,
  type HaChatStep,
  type HaChatToolCall,
};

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
