import { LitElement, css, html, nothing } from "lit";
import { customElement, property, query } from "lit/decorators.js";
import { haUiTokens } from "../../shared/ha-ui/tokens.css";

/**
 * Modal built on the native <dialog>: showModal() traps focus, closes on Escape and
 * returns focus to the opener. `open` is the source of truth; a native close
 * (Escape) is reported with a `close` event so the owner can reset its state.
 * While `busy` (a write is in flight) it refuses to close, so the result stays visible.
 */
@customElement("openwrt-dialog")
export class OpenWrtDialog extends LitElement {
  @property({ type: Boolean }) public open = false;
  @property({ type: Boolean }) public busy = false;
  /** Role "alertdialog", for a question the user has to answer. */
  @property({ type: Boolean }) public alert = false;
  @property() public heading = "";
  /** Text under the heading, linked with aria-describedby (the slot cannot be, it is in another tree). */
  @property() public description = "";
  @query("dialog") private _dialog!: HTMLDialogElement;

  static styles = [haUiTokens, css`
    dialog { box-sizing: border-box; width: min(520px, 92vw); padding: 20px; border: 1px solid var(--ha-ui-glass-border); border-radius: 16px; background: var(--card-background-color, #1c1c1c); color: var(--primary-text-color); box-shadow: var(--ha-ui-shadow-float); }
    dialog[open] { animation: ha-modal-in 200ms var(--ha-ui-spring) both; }
    dialog::backdrop { background: rgba(0, 0, 0, 0.5); }
    h2 { margin: 0 0 14px; font-size: 1.1rem; }
    p { margin: 0 0 12px; }
    @media (prefers-reduced-motion: reduce) { dialog[open] { animation: none; } }
  `];

  protected updated(): void {
    if (this.open && !this._dialog.open) this._dialog.showModal();
    else if (!this.open && this._dialog.open) this._dialog.close();
  }

  /** Escape. */
  private _onCancel = (e: Event): void => {
    if (this.busy) e.preventDefault();
  };

  private _onClose = (): void => {
    if (this.busy) {
      // Browsers can close a dialog whose cancel was refused (Chrome on a second Escape): reopen it.
      if (!this._dialog.open) this._dialog.showModal();
      return;
    }
    this.open = false;
    this.dispatchEvent(new Event("close"));
  };

  protected render() {
    return html`<dialog role=${this.alert ? "alertdialog" : nothing} aria-labelledby="title" aria-describedby=${this.description ? "description" : nothing} @cancel=${this._onCancel} @close=${this._onClose}>
      <h2 id="title">${this.heading}</h2>
      ${this.description ? html`<p id="description">${this.description}</p>` : nothing}
      <slot></slot>
    </dialog>`;
  }
}
