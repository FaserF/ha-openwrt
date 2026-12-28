import { html, nothing, type TemplateResult } from "lit";
import { renderRichMarkdown } from "./markdown";
import { renderEmptyState, renderStatusPill } from "./primitives";
import type { HaChatComposerOptions, HaChatMessage } from "./chat-types";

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
