import { css, html, nothing, type TemplateResult } from "lit";

export const haCommandPaletteStyles = css`
  dialog.ha-cmd-dialog {
    position: fixed;
    inset: min(12dvh, 92px) 16px auto 16px;
    margin: 0 auto;
    padding: 0;
    width: min(580px, calc(100vw - 32px));
    max-height: min(72dvh, 520px);
    display: flex;
    flex-direction: column;
    border-radius: 18px;
    background: var(--ha-ui-sheet-bg, var(--surface));
    color: var(--primary-text-color, var(--faserf-text));
    border: 1px solid var(--ha-ui-glass-border);
    box-shadow: var(--ha-ui-shadow-float, var(--faserf-shadow-4));
    overflow: hidden;
    opacity: 1;
    transform: translate3d(0, 0, 0) scale(1);
    transition:
      opacity 180ms var(--ha-ui-spring),
      transform 220ms var(--ha-ui-spring),
      overlay 180ms allow-discrete,
      display 180ms allow-discrete;
  }

  dialog.ha-cmd-dialog::backdrop {
    background: var(--faserf-overlay, rgba(0, 0, 0, 0.56));
    backdrop-filter: blur(8px);
    -webkit-backdrop-filter: blur(8px);
    opacity: 1;
    transition:
      opacity 180ms ease,
      overlay 180ms allow-discrete,
      display 180ms allow-discrete;
  }

  @starting-style {
    dialog.ha-cmd-dialog[open] {
      opacity: 0;
      transform: translate3d(0, 10px, 0) scale(0.97);
    }
    dialog.ha-cmd-dialog[open]::backdrop {
      opacity: 0;
    }
  }

  @media (prefers-reduced-motion: reduce) {
    dialog.ha-cmd-dialog,
    dialog.ha-cmd-dialog::backdrop {
      transition: none;
      transform: none;
    }
    dialog.ha-cmd-dialog::backdrop {
      backdrop-filter: none;
      -webkit-backdrop-filter: none;
    }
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
    background: transparent;
    color: var(--primary-text-color);
    font: inherit;
    font-size: 0.96rem;
    padding: 4px 0;
  }

  .ha-cmd-input:focus-visible {
    outline: 2px solid var(--faserf-focus-ring, Highlight);
    outline-offset: 2px;
    border-radius: 6px;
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
    overscroll-behavior: contain;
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
    min-height: var(--faserf-tap-min, 44px);
    text-align: start;
    border: none;
    border-radius: 10px;
    padding: 10px 12px;
    background: transparent;
    color: var(--primary-text-color);
    font: inherit;
    cursor: pointer;
  }

  .ha-cmd-item:hover,
  .ha-cmd-item.active,
  .ha-cmd-item[aria-selected="true"] {
    background: color-mix(in srgb, var(--accent) 14%, var(--surface-2));
  }

  .ha-cmd-item:focus-visible {
    outline: 2px solid var(--faserf-focus-ring, Highlight);
    outline-offset: -2px;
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
  activeIndex?: number;
  onActiveIndexChange?: (idx: number) => void;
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

const PALETTE_ACTIVE_INDEX = new WeakMap<HTMLDialogElement, number>();

function setActivePaletteIndex(dlg: HTMLDialogElement, nextIdx: number, count: number): void {
  if (count <= 0) return;
  const clamped = ((nextIdx % count) + count) % count;
  PALETTE_ACTIVE_INDEX.set(dlg, clamped);
  const items = dlg.querySelectorAll<HTMLButtonElement>('[role="option"]');
  items.forEach((el, i) => {
    const active = i === clamped;
    el.classList.toggle("active", active);
    el.setAttribute("aria-selected", String(active));
    if (active) el.scrollIntoView?.({ block: "nearest" });
  });
  const input = dlg.querySelector<HTMLInputElement>('[role="combobox"]');
  const activeEl = items[clamped];
  if (input && activeEl?.id) {
    input.setAttribute("aria-activedescendant", activeEl.id);
  }
}

/** Render a Ctrl+K / Cmd+K instant-search native `<dialog>` Command Palette. */
export function renderCommandPalette(opts: CommandPaletteOptions): TemplateResult {
  if (!opts.open) return html`${nothing}`;
  const filtered = filterCommandItems(opts.items, opts.query);
  const activeIdx = Math.min(Math.max(0, opts.activeIndex ?? 0), Math.max(0, filtered.length - 1));
  const listboxId = "ha-cmd-listbox";
  const activeItem = filtered[activeIdx];
  const activeId = activeItem ? `ha-cmd-opt-${activeItem.id}` : "";
  return html`
    <dialog
      class="ha-cmd-dialog"
      open
      aria-label="Quick search"
      @cancel=${(e: Event) => {
        e.preventDefault();
        opts.onClose();
      }}
      @click=${(e: Event) => {
        if (e.target === e.currentTarget) opts.onClose();
      }}
    >
      <div class="ha-cmd-input-row">
        <span aria-hidden="true">⌕</span>
        <input
          type="search"
          role="combobox"
          aria-expanded="true"
          aria-controls=${listboxId}
          aria-autocomplete="list"
          aria-activedescendant=${activeId || nothing}
          class="ha-cmd-input"
          placeholder=${opts.placeholder ?? "Search tabs, accounts, assets, actions..."}
          .value=${opts.query}
          autofocus
          @input=${(e: Event) => {
            const dlg = (e.target as HTMLElement).closest("dialog") as HTMLDialogElement | null;
            if (dlg) PALETTE_ACTIVE_INDEX.set(dlg, 0);
            opts.onActiveIndexChange?.(0);
            opts.onQuery((e.target as HTMLInputElement).value);
          }}
          @keydown=${(e: KeyboardEvent) => {
            const dlg = (e.currentTarget as HTMLElement).closest("dialog") as HTMLDialogElement | null;
            const cur = dlg ? (PALETTE_ACTIVE_INDEX.get(dlg) ?? activeIdx) : activeIdx;
            if (e.key === "Escape") {
              e.preventDefault();
              opts.onClose();
            } else if (e.key === "ArrowDown" && filtered.length > 0) {
              e.preventDefault();
              const next = (cur + 1) % filtered.length;
              if (dlg) setActivePaletteIndex(dlg, next, filtered.length);
              opts.onActiveIndexChange?.(next);
            } else if (e.key === "ArrowUp" && filtered.length > 0) {
              e.preventDefault();
              const next = (cur - 1 + filtered.length) % filtered.length;
              if (dlg) setActivePaletteIndex(dlg, next, filtered.length);
              opts.onActiveIndexChange?.(next);
            } else if (e.key === "Home" && filtered.length > 0) {
              e.preventDefault();
              if (dlg) setActivePaletteIndex(dlg, 0, filtered.length);
              opts.onActiveIndexChange?.(0);
            } else if (e.key === "End" && filtered.length > 0) {
              e.preventDefault();
              const next = filtered.length - 1;
              if (dlg) setActivePaletteIndex(dlg, next, filtered.length);
              opts.onActiveIndexChange?.(next);
            } else if (e.key === "Enter" && filtered.length > 0) {
              e.preventDefault();
              const selected = filtered[cur] ?? filtered[0];
              opts.onClose();
              selected.run();
            }
          }}
        />
        <span class="ha-cmd-kbd">ESC</span>
      </div>
      <div id=${listboxId} class="ha-cmd-list" role="listbox" aria-label="Search results">
        ${filtered.length === 0
          ? html`<div class="ha-cmd-empty" role="status">${opts.emptyText ?? "No matching results."}</div>`
          : filtered.map(
              (item, idx) => html`
                <button
                  id=${`ha-cmd-opt-${item.id}`}
                  type="button"
                  class=${`ha-cmd-item ${idx === activeIdx ? "active" : ""}`}
                  role="option"
                  aria-selected=${String(idx === activeIdx)}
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
    </dialog>
  `;
}
