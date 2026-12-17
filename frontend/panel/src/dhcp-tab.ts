import { LitElement, css, html, nothing } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import type { HassLike, StaticLease, StaticLeases } from "../../shared/types";
import { callAction, errMsg } from "./actions";
import { confirmDialog } from "./dialog";
import { panelStyles } from "./styles";

/** `editing`: an existing reservation, whose MAC (its identity) cannot change. */
interface Draft { editing: boolean; name: string; macs: string; ip: string }

const label = (l: StaticLease) => l.name || l.macs.join(", ");

@customElement("openwrt-dhcp-tab")
export class OpenWrtDhcpTab extends LitElement {
  @property({ attribute: false }) public hass?: HassLike;
  @property() public entryId = "";
  @state() private _data?: StaticLeases;
  @state() private _error = "";
  @state() private _filter = "";
  @state() private _form?: Draft;
  @state() private _confirm?: StaticLease;
  @state() private _dialogError = "";
  @state() private _busy = false;

  static styles = [panelStyles, css`p { margin: 0 0 12px; }`];

  protected willUpdate(changed: Map<string, unknown>): void {
    if (changed.has("entryId")) this._data = undefined; // never show one router's list under another
  }

  protected updated(changed: Map<string, unknown>): void {
    if (changed.has("entryId") && this.entryId && this.hass) void this._load();
  }

  private async _load(): Promise<void> {
    const id = this.entryId;
    try {
      const data = await callAction<StaticLeases>(this.hass!, "list_static_leases", id);
      if (id !== this.entryId) return; // the router changed while loading
      this._data = data;
      this._error = "";
    } catch (err) {
      if (id === this.entryId) this._error = errMsg(err);
    }
  }

  /** Run a write; on success close the dialogs and re-list, on failure show the message in the dialog. */
  private async _write(service: string, data: Record<string, unknown>, response: boolean): Promise<void> {
    this._busy = true;
    this._dialogError = "";
    try {
      await callAction(this.hass!, service, this.entryId, data, response);
      this._form = this._confirm = undefined;
      await this._load();
    } catch (err) {
      this._dialogError = errMsg(err);
    } finally {
      this._busy = false;
    }
  }

  private _save = (e: Event): void => {
    e.preventDefault();
    const f = this._form!;
    void this._write("set_static_lease", {
      mac: f.macs.split(/[\s,]+/).filter(Boolean),
      ip: f.ip.trim(),
      ...(f.name.trim() ? { name: f.name.trim() } : {})
    }, true);
  };

  private _open(l?: StaticLease): void {
    this._dialogError = "";
    this._form = { editing: !!l, name: l?.name ?? "", macs: l?.macs.join(", ") ?? "", ip: l?.ip ?? "" };
  }

  private _field = (key: keyof Draft) => (e: Event) => {
    this._form = { ...this._form!, [key]: (e.target as HTMLInputElement).value };
  };

  private _closeDialogs = (): void => {
    this._form = this._confirm = undefined;
  };

  private _active(l: StaticLease): string {
    if (!l.active) return "No";
    return l.active.ip === l.ip ? "Yes" : `Yes, live IP ${l.active.ip}`;
  }

  protected render() {
    const d = this._data;
    const q = this._filter.trim().toLowerCase();
    const rows = (d?.leases ?? []).filter(
      (l) => !q || l.name.toLowerCase().includes(q) || l.ip.includes(q) || l.macs.some((m) => m.toLowerCase().includes(q))
    );
    const f = this._form;
    return html`
      ${this._error ? html`<div class="err" role="alert">${this._error}</div>` : nothing}
      ${d && !d.dhcp.enabled ? html`
        <div class="card">This router does not serve DHCP, so it has no reservations to manage. Pick the router that runs DHCP (usually the main router).</div>
      ` : d ? html`
        <div class="toolbar">
          <label class="grow">Filter reservations
            <input type="search" placeholder="Hostname, IP or MAC" .value=${this._filter} @input=${(e: Event) => (this._filter = (e.target as HTMLInputElement).value)} />
          </label>
          <button type="button" @click=${() => this._open()}>Add reservation</button>
          <button type="button" class="secondary" @click=${this._load}>Refresh</button>
        </div>
        ${d.dhcp.subnet ? html`<p class="muted">Subnet ${d.dhcp.subnet}${d.dhcp.pool_start ? html`, dynamic pool ${d.dhcp.pool_start} to ${d.dhcp.pool_end}` : nothing}</p>` : nothing}
        <div class="card">
          <table>
            <thead><tr><th>Hostname</th><th>MAC</th><th>IP</th><th>Active now</th><th></th></tr></thead>
            <tbody>
              ${rows.map((l) => html`<tr>
                <td>${l.name || "—"}</td><td>${l.macs.join(", ")}</td><td>${l.ip}</td><td>${this._active(l)}</td>
                <td class="actions">
                  <button type="button" class="secondary" aria-label="Edit ${label(l)}" @click=${() => this._open(l)}>Edit</button>
                  <button type="button" class="secondary" aria-label="Delete ${label(l)}" @click=${() => { this._dialogError = ""; this._confirm = l; }}>Delete</button>
                </td>
              </tr>`)}
            </tbody>
          </table>
          ${rows.length ? nothing : html`<p class="muted">No reservations.</p>`}
        </div>` : nothing}

      <openwrt-dialog .open=${!!f} heading=${f?.editing ? "Edit reservation" : "Add reservation"} @close=${this._closeDialogs}>
        ${f ? html`<form @submit=${this._save}>
          <label>Hostname (optional)
            <input name="name" autocomplete="off" autofocus .value=${f.name} @input=${this._field("name")} />
          </label>
          <label>MAC address
            <input name="macs" required autocomplete="off" ?readonly=${f.editing} .value=${f.macs} @input=${this._field("macs")} />
            <span class="muted">${f.editing ? "The MAC address identifies the reservation. To change it, delete the reservation and add it again." : "Separate several MAC addresses with commas."}</span>
          </label>
          <label>IP address
            <input name="ip" required autocomplete="off" inputmode="decimal" .value=${f.ip} @input=${this._field("ip")} />
          </label>
          ${this._dialogError ? html`<div class="err" role="alert">${this._dialogError}</div>` : nothing}
          <div class="buttons">
            <button type="button" class="secondary" @click=${this._closeDialogs}>Cancel</button>
            <button type="submit" ?disabled=${this._busy}>Save</button>
          </div>
        </form>` : nothing}
      </openwrt-dialog>

      ${confirmDialog({
        open: !!this._confirm, heading: "Delete reservation?", busy: this._busy, error: this._dialogError,
        message: this._confirm ? `Delete the reservation of ${label(this._confirm)} (${this._confirm.ip})?` : "",
        onConfirm: () => void this._write("delete_static_lease", { mac: this._confirm!.macs[0] }, false),
        onClose: this._closeDialogs
      })}
    `;
  }
}
