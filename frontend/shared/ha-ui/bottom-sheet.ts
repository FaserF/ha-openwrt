import { css, html, nothing, type TemplateResult } from "lit";

/**
 * Native-feeling mobile bottom sheet that automatically morphs into a centered
 * glass modal on desktop (>= 720px).
 */
export const haBottomSheetStyles = css`
  .ha-sheet-backdrop {
    position: fixed;
    inset: 0;
    z-index: 80;
    display: flex;
    align-items: flex-end;
    justify-content: center;
    background: rgba(0, 0, 0, 0.56);
    backdrop-filter: blur(8px);
    -webkit-backdrop-filter: blur(8px);
    animation: ha-sheet-fade 160ms ease both;
  }

  .ha-sheet-panel {
    width: 100%;
    max-width: 600px;
    max-height: min(88dvh, 820px);
    display: flex;
    flex-direction: column;
    border-radius: 22px 22px 0 0;
    background: var(--ha-ui-sheet-bg, var(--surface));
    border: 1px solid var(--ha-ui-glass-border);
    border-bottom: none;
    box-shadow: var(--faserf-sheet-shadow, 0 -10px 40px rgba(0, 0, 0, 0.36));
    padding: 8px 18px calc(18px + env(safe-area-inset-bottom, 0px));
    overflow: hidden;
    animation: ha-sheet-up 240ms var(--ha-ui-spring) both;
  }

  @media (min-width: 720px) {
    .ha-sheet-backdrop {
      align-items: center;
      padding: 20px;
    }

    .ha-sheet-panel {
      width: min(620px, 100%);
      max-height: min(86vh, 780px);
      border-radius: 20px;
      border-bottom: 1px solid var(--ha-ui-glass-border);
      padding: 18px 22px 22px;
      animation: ha-modal-in 220ms var(--ha-ui-spring) both;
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
    padding-right: 2px;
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

  @keyframes ha-sheet-fade {
    from { opacity: 0; }
    to { opacity: 1; }
  }

  @keyframes ha-sheet-up {
    from { transform: translate3d(0, 32px, 0); opacity: 0.6; }
    to { transform: translate3d(0, 0, 0); opacity: 1; }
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
}

/** Render an accessible mobile Bottom Sheet / desktop Glass Modal. */
export function renderBottomSheet(opts: BottomSheetOptions): TemplateResult {
  if (!opts.open) return html`${nothing}`;
  return html`
    <div
      class="ha-sheet-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label=${opts.title}
      @click=${(e: Event) => {
        if (e.target === e.currentTarget) opts.onClose();
      }}
    >
      <div class="ha-sheet-panel">
        <div class="ha-sheet-handle" aria-hidden="true"></div>
        <div class="ha-sheet-head">
          <div>
            <h2 class="ha-sheet-title">${opts.title}</h2>
            ${opts.subtitle ? html`<p class="ha-sheet-subtitle">${opts.subtitle}</p>` : nothing}
          </div>
          <button
            type="button"
            class="ha-icon-btn"
            aria-label=${opts.closeLabel ?? "Close"}
            title=${opts.closeLabel ?? "Close"}
            @click=${opts.onClose}
          >
            ✕
          </button>
        </div>
        <div class="ha-sheet-body">${opts.body}</div>
        ${opts.footer ? html`<div class="ha-sheet-footer">${opts.footer}</div>` : nothing}
      </div>
    </div>
  `;
}
