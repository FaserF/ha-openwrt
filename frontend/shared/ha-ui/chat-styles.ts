import { css } from "lit";
import { haMarkdownStyles } from "./markdown";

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
      grid-template-columns: 320px minmax(0, 1fr);
      min-height: min(68dvh, 720px);
      height: min(74dvh, 780px);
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
      display: flex;
      flex-direction: column;
      gap: 6px;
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
    }
    .ha-chat-sidebar-search input:focus-visible {
      outline: 2px solid var(--faserf-focus-ring, Highlight);
      outline-offset: 2px;
      border-color: color-mix(in srgb, var(--accent) 55%, var(--ha-ui-glass-border));
    }
    .ha-chat-sidebar-filters {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
      flex-wrap: wrap;
      font-size: 0.72rem;
      color: var(--muted);
    }
    .ha-chat-session-list {
      flex: 1 1 auto;
      overflow-y: auto;
      display: flex;
      flex-direction: column;
      padding: 6px;
      gap: 4px;
    }
    .ha-chat-group {
      display: flex;
      flex-direction: column;
      gap: 2px;
      margin-bottom: 4px;
    }
    .ha-chat-group-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
      width: 100%;
      padding: 6px 8px;
      border: none;
      border-radius: 8px;
      background: transparent;
      color: var(--muted);
      font: inherit;
      font-size: 0.72rem;
      font-weight: 700;
      letter-spacing: 0.03em;
      text-transform: uppercase;
      cursor: pointer;
    }
    .ha-chat-group-head:hover {
      background: var(--surface-2, rgba(255, 255, 255, 0.04));
      color: var(--primary-text-color);
    }
    .ha-chat-group-body {
      display: flex;
      flex-direction: column;
      gap: 3px;
      padding-left: 2px;
    }
    .ha-chat-session-wrap {
      position: relative;
      display: flex;
      align-items: stretch;
      border-radius: 12px;
      border: 1px solid transparent;
      transition: background 140ms ease, border-color 140ms ease;
    }
    .ha-chat-session-wrap:hover {
      background: var(--surface-2, rgba(255, 255, 255, 0.05));
    }
    .ha-chat-session-wrap.active {
      background: color-mix(in srgb, var(--accent) 16%, var(--ha-ui-glass-elevated));
      border-color: color-mix(in srgb, var(--accent) 34%, var(--ha-ui-glass-border));
    }
    .ha-chat-session-item {
      display: flex;
      align-items: center;
      gap: 9px;
      flex: 1 1 auto;
      min-width: 0;
      text-align: left;
      padding: 8px 10px;
      border: none;
      background: transparent;
      color: var(--primary-text-color);
      cursor: pointer;
      font: inherit;
    }
    .ha-chat-avatar {
      position: relative;
      width: 32px;
      height: 32px;
      border-radius: 50%;
      flex-shrink: 0;
      display: grid;
      place-items: center;
      font-size: 0.76rem;
      font-weight: 700;
      background: color-mix(in srgb, var(--accent) 20%, var(--surface-2));
      color: var(--primary-text-color);
    }
    .ha-chat-avatar-dot {
      position: absolute;
      right: 0;
      bottom: 0;
      width: 9px;
      height: 9px;
      border-radius: 50%;
      background: var(--pos, #22c55e);
      border: 2px solid var(--surface-1, var(--ha-ui-glass-bg));
    }
    .ha-chat-session-content {
      display: flex;
      flex-direction: column;
      gap: 2px;
      flex: 1 1 auto;
      min-width: 0;
    }
    .ha-chat-session-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
      min-width: 0;
    }
    .ha-chat-session-title {
      font-size: 0.84rem;
      font-weight: 600;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .ha-chat-session-sub {
      font-size: 0.72rem;
      color: var(--muted);
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .ha-chat-session-actions {
      display: none;
      align-items: center;
      gap: 2px;
      padding-right: 4px;
      flex-shrink: 0;
    }
    .ha-chat-session-wrap:hover .ha-chat-session-actions,
    .ha-chat-session-wrap:focus-within .ha-chat-session-actions,
    .ha-chat-session-wrap.active .ha-chat-session-actions {
      display: flex;
    }
    .ha-chat-mini-btn {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      width: 24px;
      height: 24px;
      border-radius: 6px;
      border: none;
      background: transparent;
      color: var(--muted);
      cursor: pointer;
      font-size: 0.74rem;
      padding: 0;
    }
    .ha-chat-mini-btn:hover {
      background: var(--surface-2, rgba(255, 255, 255, 0.1));
      color: var(--primary-text-color);
    }
    .ha-chat-mini-btn.danger:hover {
      color: var(--neg);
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
      flex-wrap: wrap;
    }
    .ha-chat-readonly-bar {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      padding: 7px 14px;
      font-size: 0.76rem;
      color: var(--warn, #f59e0b);
      background: color-mix(in srgb, var(--warn, #f59e0b) 10%, transparent);
      border-bottom: 1px solid var(--ha-ui-glass-border);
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
      display: flex;
      flex-direction: column;
      gap: 6px;
    }
    .ha-chat-toolbar {
      display: flex;
      align-items: center;
      gap: 6px;
      flex-wrap: wrap;
      font-size: 0.74rem;
    }
    .ha-chat-back-btn {
      display: none;
    }
    @media (max-width: 780px) {
      .ha-chat-master-detail {
        grid-template-columns: 1fr;
        height: calc(100dvh - 180px - env(safe-area-inset-bottom, 0px));
        min-height: 440px;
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
      .ha-chat-session-actions {
        display: flex;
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
      max-width: min(88%, 720px);
      padding: 11px 14px;
      border-radius: 16px;
      border: 1px solid var(--ha-ui-glass-border);
      background: var(--ha-ui-glass-bg);
      backdrop-filter: var(--ha-ui-glass-blur);
      -webkit-backdrop-filter: var(--ha-ui-glass-blur);
      animation: ha-tab-enter 200ms var(--ha-ui-spring) both;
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
      font-size: 0.78rem;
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
    @keyframes ha-blink {
      0%, 49% { opacity: 1; }
      50%, 100% { opacity: 0; }
    }
    .ha-stream-cursor {
      display: inline-block;
      width: 7px;
      height: 14px;
      margin-left: 2px;
      vertical-align: text-bottom;
      border-radius: 2px;
      background: var(--accent);
      animation: ha-blink 900ms steps(1) infinite;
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
    }
    .ha-chat-input:focus-visible {
      outline: 2px solid var(--faserf-focus-ring, Highlight);
      outline-offset: 2px;
      border-radius: 6px;
    }
  `,
];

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
