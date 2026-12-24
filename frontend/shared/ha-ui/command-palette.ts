import { css, html, nothing, type TemplateResult } from "lit";

export const haCommandPaletteStyles = css`
  .ha-cmd-backdrop {
    position: fixed;
    inset: 0;
    z-index: 90;
    display: flex;
    align-items: flex-start;
    justify-content: center;
    padding: min(12vh, 92px) 16px 20px;
    background: rgba(0, 0, 0, 0.56);
    backdrop-filter: blur(8px);
    -webkit-backdrop-filter: blur(8px);
  }

  .ha-cmd-box {
    width: min(580px, 100%);
    max-height: min(72vh, 520px);
    display: flex;
    flex-direction: column;
    border-radius: 18px;
    background: var(--ha-ui-sheet-bg, var(--surface));
    border: 1px solid var(--ha-ui-glass-border);
    box-shadow: var(--ha-ui-shadow-float, 0 22px 48px rgba(0, 0, 0, 0.42));
    overflow: hidden;
    animation: ha-modal-in 180ms var(--ha-ui-spring) both;
  }

  .ha-cmd-input-row {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 12px 16px;
    border-bottom: 1px solid var(--ha-ui-hairline, var(--border));
  }

  .ha-cmd-input {
    flex: 1;
    border: none;
    outline: none;
    background: transparent;
    color: var(--primary-text-color);
    font: inherit;
    font-size: 0.96rem;
    padding: 4px 0;
  }

  .ha-cmd-kbd {
    font-size: 0.68rem;
    font-weight: 700;
    padding: 2px 6px;
    border-radius: 6px;
    background: var(--surface-2);
    border: 1px solid var(--ha-ui-hairline, var(--border));
    color: var(--muted);
  }

  .ha-cmd-list {
    overflow-y: auto;
    padding: 6px;
    display: flex;
    flex-direction: column;
    gap: 2px;
  }

  .ha-cmd-item {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    width: 100%;
    text-align: left;
    border: none;
    border-radius: 10px;
    padding: 10px 12px;
    background: transparent;
    color: var(--primary-text-color);
    font: inherit;
    cursor: pointer;
  }

  .ha-cmd-item:hover,
  .ha-cmd-item.active {
    background: color-mix(in srgb, var(--accent) 14%, var(--surface-2));
  }

  .ha-cmd-item-title {
    font-size: 0.88rem;
    font-weight: 600;
  }

  .ha-cmd-item-sub {
    font-size: 0.76rem;
    color: var(--muted);
  }

  .ha-cmd-empty {
    padding: 22px 16px;
    text-align: center;
    font-size: 0.84rem;
    color: var(--muted);
  }
`;

export interface CommandPaletteItem {
  id: string;
  title: string;
  subtitle?: string;
  group?: string;
  keywords?: string;
  rightText?: string;
  run: () => void;
}

export interface CommandPaletteOptions {
  open: boolean;
  query: string;
  items: ReadonlyArray<CommandPaletteItem>;
  onQuery: (q: string) => void;
  onClose: () => void;
  placeholder?: string;
  emptyText?: string;
}

/** Filter items by query string (case-insensitive across title, subtitle, group, keywords). */
export function filterCommandItems(
  items: ReadonlyArray<CommandPaletteItem>,
  query: string,
): CommandPaletteItem[] {
  const q = query.trim().toLowerCase();
  if (!q) return items.slice(0, 20);
  return items
    .filter((item) => {
      const hay = `${item.title} ${item.subtitle ?? ""} ${item.group ?? ""} ${item.keywords ?? ""}`.toLowerCase();
      return hay.includes(q);
    })
    .slice(0, 25);
}

/** Render a Ctrl+K / Cmd+K instant-search Command Palette overlay. */
export function renderCommandPalette(opts: CommandPaletteOptions): TemplateResult {
  if (!opts.open) return html`${nothing}`;
  const filtered = filterCommandItems(opts.items, opts.query);
  return html`
    <div
      class="ha-cmd-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label="Quick search"
      @click=${(e: Event) => {
        if (e.target === e.currentTarget) opts.onClose();
      }}
    >
      <div class="ha-cmd-box">
        <div class="ha-cmd-input-row">
          <span aria-hidden="true">⌕</span>
          <input
            type="search"
            class="ha-cmd-input"
            placeholder=${opts.placeholder ?? "Search tabs, accounts, assets, actions..."}
            .value=${opts.query}
            autofocus
            @input=${(e: Event) => opts.onQuery((e.target as HTMLInputElement).value)}
            @keydown=${(e: KeyboardEvent) => {
              if (e.key === "Escape") {
                e.preventDefault();
                opts.onClose();
              } else if (e.key === "Enter" && filtered.length > 0) {
                e.preventDefault();
                const first = filtered[0];
                opts.onClose();
                first.run();
              }
            }}
          />
          <span class="ha-cmd-kbd">ESC</span>
        </div>
        <div class="ha-cmd-list" role="listbox">
          ${filtered.length === 0
            ? html`<div class="ha-cmd-empty">${opts.emptyText ?? "No matching results."}</div>`
            : filtered.map(
                (item) => html`
                  <button
                    type="button"
                    class="ha-cmd-item"
                    role="option"
                    @click=${() => {
                      opts.onClose();
                      item.run();
                    }}
                  >
                    <div>
                      <div class="ha-cmd-item-title">${item.title}</div>
                      ${item.subtitle || item.group
                        ? html`<div class="ha-cmd-item-sub">${item.group ? `${item.group} · ` : ""}${item.subtitle ?? ""}</div>`
                        : nothing}
                    </div>
                    ${item.rightText ? html`<span class="ha-cmd-kbd">${item.rightText}</span>` : nothing}
                  </button>
                `,
              )}
        </div>
      </div>
    </div>
  `;
}
