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

export const haChatStyles = [
  haMarkdownStyles,
  css`
    .ha-chat-shell {
      display: flex;
      flex-direction: column;
      gap: 12px;
    }
    .ha-chat-feed {
      display: flex;
      flex-direction: column;
      gap: 10px;
      max-height: 58vh;
      overflow-y: auto;
      padding: 4px 2px;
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
