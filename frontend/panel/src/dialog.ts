import { LitElement, css, html, nothing } from "lit";
import { customElement, property, query } from "lit/decorators.js";
import { haUiTokens } from "../../shared/ha-ui/tokens.css";

/**
 * Modal built on the native <dialog>: showModal() traps focus, closes on Escape and
 * returns focus to the opener. `open` is the source of truth; a native close
 * (Escape) is reported with a `close` event so the owner can reset its state.
 */
@customElement("openwrt-dialog")
export class OpenWrtDialog extends LitElement {
  @property({ type: Boolean }) public open = false;
  @property() public heading = "";
  @query("dialog") private _dialog!: HTMLDialogElement;

  static styles = [haUiTokens, css`
    dialog { box-sizing: border-box; width: min(520px, 92vw); padding: 20px; border: 1px solid var(--ha-ui-glass-border); border-radius: 16px; background: var(--card-background-color, #1c1c1c); color: var(--primary-text-color); box-shadow: var(--ha-ui-shadow-float); }
    dialog[open] { animation: ha-modal-in 200ms var(--ha-ui-spring) both; }
    dialog::backdrop { background: rgba(0, 0, 0, 0.5); }
    h2 { margin: 0 0 14px; font-size: 1.1rem; }
    @media (prefers-reduced-motion: reduce) { dialog[open] { animation: none; } }
  `];

  protected updated(): void {
    if (this.open && !this._dialog.open) this._dialog.showModal();
    else if (!this.open && this._dialog.open) this._dialog.close();
  }

  private _onClose = (): void => {
    this.open = false;
    this.dispatchEvent(new Event("close"));
  };

  protected render() {
    return html`<dialog aria-labelledby="title" @close=${this._onClose}>
      <h2 id="title">${this.heading}</h2>
      <slot></slot>
    </dialog>`;
  }
}

/** Delete confirmation; Cancel has the initial focus so Enter does not delete by accident. */
export const confirmDialog = (o: {
  open: boolean; heading: string; message: string; error: string; busy: boolean;
  onConfirm: () => void; onClose: () => void;
}) => html`
  <openwrt-dialog .open=${o.open} heading=${o.heading} @close=${o.onClose}>
    ${o.open ? html`
      <p>${o.message}</p>
      ${o.error ? html`<div class="err" role="alert">${o.error}</div>` : nothing}
      <div class="buttons">
        <button type="button" class="secondary" autofocus @click=${o.onClose}>Cancel</button>
        <button type="button" class="danger" ?disabled=${o.busy} @click=${o.onConfirm}>Delete</button>
      </div>` : nothing}
  </openwrt-dialog>`;
