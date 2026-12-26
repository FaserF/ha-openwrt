import { LitElement, html, nothing, type TemplateResult } from "lit";
import { property, state } from "lit/decorators.js";
import type { HassLike } from "../../types";
import { callAction, errMsg } from "./actions";
import "./dialog";

/** Shown in place of the buttons of a row that can only be changed in LuCI; `why` is the reason. */
export const readOnlyNote = (why: string) => html`<span class="muted note">Read-only: ${why} Edit it in LuCI.</span>`;

/**
 * What the DHCP and DNS tabs share: list the items of one router through an openwrt action
 * (the newest answer wins), add/edit in a form dialog, delete after a confirmation, and show
 * the error of a failed write where the user is looking.
 * TData is the response of the list action, TItem one row, TDraft the state of the form.
 */
export abstract class ActionTab<TData, TItem, TDraft> extends LitElement {
  /** Not reactive: it is only used to call actions, and Home Assistant replaces it on every state change. */
  public hass?: HassLike;
  @property() public entryId = "";
  @state() protected _data?: TData;
  @state() protected _error = "";
  @state() protected _loading = false;
  @state() protected _form?: TDraft;
  @state() protected _confirm?: TItem;
  @state() protected _dialogError = "";
  @state() protected _busy = false;

  protected abstract readonly _listService: string;
  /** Called when the form is submitted; validates, then calls `_write`. */
  protected abstract _submit(): void;
  private _seq = 0;

  protected willUpdate(changed: Map<string, unknown>): void {
    if (changed.has("entryId")) {
      // Never show one router's list or error under another; `updated` then loads the new router,
      // which also supersedes an answer still in flight for the old one.
      this._data = undefined;
      this._error = "";
      if (this.entryId && this.hass) {
        this._loading = true;
      }
    }
  }

  protected updated(changed: Map<string, unknown>): void {
    if (changed.has("entryId") && this.entryId && this.hass) void this._startLoad(false);
  }

  protected _load = (): Promise<void> => this._startLoad(true);

  private async _startLoad(setLoading: boolean): Promise<void> {
    const seq = ++this._seq;
    if (setLoading) this._loading = true;
    let data: TData | undefined;
    let error = "";
    try {
      data = await callAction<TData>(this.hass!, this._listService, this.entryId);
    } catch (err) {
      error = errMsg(err);
    }
    if (seq !== this._seq) return; // a newer load or a router change took over
    this._loading = false;
    if (error) this._error = error;
    else {
      this._data = data;
      this._error = "";
    }
  }

  /**
   * Run a write, then list again. On success the dialogs close; on failure they stay open with the
   * message, and the list is still refreshed: a failed reload or a lost connection can leave the
   * change saved on the router.
   */
  protected async _write(service: string, data: Record<string, unknown>): Promise<void> {
    const deleting = !!this._confirm;
    this._busy = true;
    this._dialogError = "";
    let saved = true;
    try {
      await callAction(this.hass!, service, this.entryId, data, false);
    } catch (err) {
      this._dialogError = errMsg(err);
      saved = false;
    } finally {
      this._busy = false;
    }
    if (saved) this._closeDialogs();
    await this._load();
    if (saved && deleting) {
      // The row that had the focus is gone: continue from the button that adds one.
      await this.updateComplete;
      this.renderRoot.querySelector<HTMLElement>("#add")?.focus();
    }
  }

  protected _openForm(draft: TDraft): void {
    this._dialogError = "";
    this._form = draft;
  }

  protected _askDelete(item: TItem): void {
    this._dialogError = "";
    this._confirm = item;
  }

  protected _closeDialogs = (): void => {
    this._form = this._confirm = undefined;
  };

  protected _field = (key: keyof TDraft) => (e: Event) => {
    this._form = { ...this._form!, [key]: (e.target as HTMLInputElement).value };
  };

  private _onSubmit = (e: Event): void => {
    e.preventDefault();
    this._submit();
  };

  /** Load error and loading state, shown above the list. */
  protected _status() {
    return html`
      ${this._error ? html`<div class="err" role="alert">${this._error}</div>` : nothing}
      ${this._loading && !this._data ? html`<p class="muted" role="status">Loading…</p>` : nothing}`;
  }

  /** A labelled input; its hint sits outside the label and is linked with aria-describedby. */
  protected _input(
    f: TDraft,
    key: keyof TDraft & string,
    text: string,
    o: { required?: boolean; readonly?: boolean; autofocus?: boolean; hint?: string; placeholder?: string; type?: string; inputmode?: string } = {}
  ) {
    return html`<div class="field">
      <label>${text}
        <input name=${key} type=${o.type ?? "text"} autocomplete="off" inputmode=${o.inputmode ?? nothing} placeholder=${o.placeholder ?? nothing}
          ?autofocus=${o.autofocus} ?required=${o.required} ?readonly=${o.readonly}
          aria-describedby=${o.hint ? "hint-" + key : nothing} .value=${f[key] as string} @input=${this._field(key)} />
      </label>
      ${o.hint ? html`<span id=${"hint-" + key} class="muted">${o.hint}</span>` : nothing}
    </div>`;
  }

  protected _formDialog(heading: string, fields: (form: TDraft) => TemplateResult) {
    const f = this._form;
    return html`
      <openwrt-dialog .open=${!!f} .busy=${this._busy} heading=${heading} @close=${this._closeDialogs}>
        ${f ? html`<form @submit=${this._onSubmit}>
          ${fields(f)}
          ${this._dialogError ? html`<div class="err" role="alert">${this._dialogError}</div>` : nothing}
          <div class="buttons">
            <button type="button" class="secondary" ?disabled=${this._busy} @click=${this._closeDialogs}>Cancel</button>
            <button type="submit" ?disabled=${this._busy}>Save</button>
          </div>
        </form>` : nothing}
      </openwrt-dialog>`;
  }

  /** Delete confirmation; Cancel has the initial focus so Enter does not delete by accident. */
  protected _confirmDialog(heading: string, message: string, onConfirm: () => void) {
    return html`
      <openwrt-dialog alert .open=${!!this._confirm} .busy=${this._busy} heading=${heading} description=${message} @close=${this._closeDialogs}>
        ${this._confirm ? html`
          ${this._dialogError ? html`<div class="err" role="alert">${this._dialogError}</div>` : nothing}
          <div class="buttons">
            <button type="button" class="secondary" autofocus ?disabled=${this._busy} @click=${this._closeDialogs}>Cancel</button>
            <button type="button" class="danger" ?disabled=${this._busy} @click=${onConfirm}>Delete</button>
          </div>` : nothing}
      </openwrt-dialog>`;
  }
}
