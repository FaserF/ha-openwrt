import { css, html, nothing, type TemplateResult } from "lit";

/**
 * Native `<dialog>` mobile bottom sheet that automatically morphs into a centered
 * glass modal on desktop (>= 720px).
 */
export const haBottomSheetStyles = css`
  dialog.ha-sheet-dialog {
    position: fixed;
    inset: auto 0 0 0;
    margin: 0 auto;
    width: 100%;
    max-width: 600px;
    max-height: min(88dvh, 820px);
    display: flex;
    flex-direction: column;
    border-radius: 22px 22px 0 0;
    background: var(--ha-ui-sheet-bg, var(--surface));
    color: var(--primary-text-color, var(--faserf-text));
    border: 1px solid var(--ha-ui-glass-border);
    border-bottom: none;
    box-shadow: var(--faserf-sheet-shadow, var(--faserf-shadow-4));
    padding: 8px 18px calc(18px + env(safe-area-inset-bottom, 0px));
    overflow: hidden;
    opacity: 1;
    transform: translate3d(0, 0, 0);
    transition:
      opacity 220ms var(--ha-ui-spring),
      transform 260ms var(--ha-ui-spring),
      overlay 220ms allow-discrete,
      display 220ms allow-discrete;
  }

  dialog.ha-sheet-dialog::backdrop {
    background: var(--faserf-overlay, rgba(0, 0, 0, 0.56));
    backdrop-filter: blur(8px);
    -webkit-backdrop-filter: blur(8px);
    opacity: 1;
    transition:
      opacity 200ms ease,
      overlay 200ms allow-discrete,
      display 200ms allow-discrete;
  }

  @starting-style {
    dialog.ha-sheet-dialog[open] {
      opacity: 0;
      transform: translate3d(0, 28px, 0);
    }
    dialog.ha-sheet-dialog[open]::backdrop {
      opacity: 0;
    }
  }

  @media (min-width: 720px) {
    dialog.ha-sheet-dialog {
      inset: 0;
      margin: auto;
      width: min(620px, calc(100vw - 40px));
      max-height: min(86dvh, 780px);
      border-radius: 20px;
      border-bottom: 1px solid var(--ha-ui-glass-border);
      padding: 18px 22px 22px;
    }

    @starting-style {
      dialog.ha-sheet-dialog[open] {
        opacity: 0;
        transform: translate3d(0, 12px, 0) scale(0.97);
      }
    }
  }

  @media (prefers-reduced-motion: reduce) {
    dialog.ha-sheet-dialog,
    dialog.ha-sheet-dialog::backdrop {
      transition: none;
      transform: none;
    }
    dialog.ha-sheet-dialog::backdrop {
      backdrop-filter: none;
      -webkit-backdrop-filter: none;
    }
  }

  .ha-sheet-handle {
    width: 40px;
    height: 4px;
    border-radius: 999px;
    background: var(--ha-ui-hairline-strong, var(--border));
    margin: 2px auto 12px;
    flex-shrink: 0;
  }

  @media (min-width: 720px) {
    .ha-sheet-handle {
      display: none;
    }
  }

  .ha-sheet-head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 12px;
    flex-shrink: 0;
  }

  .ha-sheet-title {
    margin: 0;
    font-size: 1.08rem;
    font-weight: 800;
    letter-spacing: -0.02em;
  }

  .ha-sheet-subtitle {
    margin: 2px 0 0;
    font-size: 0.8rem;
    color: var(--muted);
  }

  .ha-sheet-body {
    flex: 1 1 auto;
    overflow-y: auto;
    -webkit-overflow-scrolling: touch;
    overscroll-behavior: contain;
    padding-inline-end: 2px;
  }

  .ha-sheet-footer {
    display: flex;
    justify-content: flex-end;
    gap: 8px;
    padding-top: 14px;
    margin-top: 12px;
    border-top: 1px solid var(--ha-ui-hairline, var(--border));
    flex-shrink: 0;
  }
`;

export interface BottomSheetOptions {
  open: boolean;
  title: string;
  subtitle?: string;
  onClose: () => void;
  body: TemplateResult;
  footer?: TemplateResult;
  closeLabel?: string;
  id?: string;
}

const SHEET_RETURN_FOCUS = new WeakMap<HTMLDialogElement, HTMLElement>();

function getDeepActive(): HTMLElement | null {
  let active: Element | null = globalThis.document?.activeElement ?? null;
  while (active && "shadowRoot" in active && (active as HTMLElement).shadowRoot?.activeElement) {
    active = (active as HTMLElement).shadowRoot!.activeElement;
  }
  return active as HTMLElement | null;
}

function handleSheetClose(dlg: HTMLDialogElement, onClose: () => void): void {
  const prev = SHEET_RETURN_FOCUS.get(dlg);
  SHEET_RETURN_FOCUS.delete(dlg);
  if (dlg.open && typeof dlg.close === "function") dlg.close();
  onClose();
  prev?.focus?.();
}

/** Render an accessible native `<dialog>` Bottom Sheet / desktop Glass Modal. */
export function renderBottomSheet(opts: BottomSheetOptions): TemplateResult {
  if (!opts.open) return html`${nothing}`;
  const titleId = `${opts.id ?? "ha-sheet"}-title`;
  return html`
    <dialog
      class="ha-sheet-dialog"
      open
      aria-labelledby=${titleId}
      @cancel=${(e: Event) => {
        e.preventDefault();
        handleSheetClose(e.currentTarget as HTMLDialogElement, opts.onClose);
      }}
      @keydown=${(e: KeyboardEvent) => {
        if (e.key === "Escape") {
          e.preventDefault();
          handleSheetClose(e.currentTarget as HTMLDialogElement, opts.onClose);
        }
      }}
      @click=${(e: Event) => {
        if (e.target === e.currentTarget) {
          handleSheetClose(e.currentTarget as HTMLDialogElement, opts.onClose);
        }
      }}
      @focusin=${(e: Event) => {
        const dlg = e.currentTarget as HTMLDialogElement;
        if (!SHEET_RETURN_FOCUS.has(dlg)) {
          const prev = getDeepActive();
          if (prev && prev !== dlg && !dlg.contains(prev)) SHEET_RETURN_FOCUS.set(dlg, prev);
        }
      }}
    >
      <div class="ha-sheet-handle" aria-hidden="true"></div>
      <div class="ha-sheet-head">
        <div>
          <h2 id=${titleId} class="ha-sheet-title">${opts.title}</h2>
          ${opts.subtitle ? html`<p class="ha-sheet-subtitle">${opts.subtitle}</p>` : nothing}
        </div>
        <button
          type="button"
          class="ha-icon-btn"
          aria-label=${opts.closeLabel ?? "Close"}
          title=${opts.closeLabel ?? "Close"}
          @click=${(e: Event) => {
            const dlg = (e.currentTarget as HTMLElement).closest("dialog") as HTMLDialogElement | null;
            if (dlg) handleSheetClose(dlg, opts.onClose);
            else opts.onClose();
          }}
        >
          ✕
        </button>
      </div>
      <div class="ha-sheet-body">${opts.body}</div>
      ${opts.footer ? html`<div class="ha-sheet-footer">${opts.footer}</div>` : nothing}
    </dialog>
  `;
}
