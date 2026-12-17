import { html, nothing } from "lit";
import { customElement, state } from "lit/decorators.js";
import type { StaticLease, StaticLeases } from "../../shared/types";
import { ActionTab, readOnlyNote } from "./action-tab";
import { panelStyles } from "./styles";

/**
 * `editing`: an existing reservation, whose MAC addresses (its identity) cannot change.
 * `origName`: its stored name, which the router keeps when none is sent, so it cannot be removed.
 */
interface Draft { editing: boolean; origName: string; name: string; macs: string; ip: string }

const label = (l: StaticLease) => l.name || l.macs.join(", ");
/** Like Home Assistant's format_mac: aa:bb:cc:dd:ee:ff from 12 hex digits with any of `:` `-` `.` or spaces, else as typed. */
const normMac = (m: string) => {
  const hex = m.toLowerCase().replace(/[:.\-\s]/g, "");
  return /^[0-9a-f]{12}$/.test(hex) ? hex.replace(/(..)(?!$)/g, "$1:") : m.toLowerCase();
};
const macList = (s: string) => s.split(/[\s,]+/).filter(Boolean).map(normMac);

@customElement("openwrt-dhcp-tab")
export class OpenWrtDhcpTab extends ActionTab<StaticLeases, StaticLease, Draft> {
  @state() private _filter = "";

  protected readonly _listService = "list_static_leases";

  static styles = [panelStyles];

  protected _submit(): void {
    const f = this._form!;
    const macs = macList(f.macs);
    // Read-only hosts count too: the router matches them by MAC address and would overwrite them.
    const clash = f.editing ? undefined : this._data?.leases.find((l) => l.macs.some((m) => macs.includes(normMac(m))));
    if (clash) {
      this._dialogError = `A reservation for ${label(clash)} already exists` + (clash.editable
        ? ". Edit it instead of adding it again."
        : " and cannot be changed here. Change it in LuCI instead.");
      return;
    }
    // The name is only sent when it changed: the router keeps the stored one otherwise.
    const name = f.name.trim();
    void this._write("set_static_lease", { mac: macs, ip: f.ip.trim(), ...(name && name !== f.origName ? { name } : {}) });
  }

  private _open(l?: StaticLease): void {
    this._openForm({ editing: !!l, origName: l?.name ?? "", name: l?.name ?? "", macs: l?.macs.join(", ") ?? "", ip: l?.ip ?? "" });
  }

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
    // `enabled` only says whether the lan interface is served: reservations of another interface are listed anyway.
    const nothingToManage = d && !d.dhcp.enabled && !d.leases.length;
    const info = d && [
      d.dhcp.subnet && `Subnet ${d.dhcp.subnet}`,
      d.dhcp.pool_start && d.dhcp.pool_end && `Dynamic pool ${d.dhcp.pool_start} to ${d.dhcp.pool_end}`
    ].filter(Boolean).join(" · ");
    return html`
      ${this._status()}
      <div class="toolbar">
        <label class="grow">Filter reservations
          <input type="search" placeholder="Name, IP or MAC" .value=${this._filter} @input=${(e: Event) => (this._filter = (e.target as HTMLInputElement).value)} />
        </label>
        ${nothingToManage ? nothing : html`<button type="button" id="add" ?disabled=${!d} @click=${() => this._open()}>Add reservation</button>`}
        <button type="button" class="secondary" @click=${this._load}>Refresh</button>
      </div>
      ${nothingToManage ? html`
        <div class="card">This router does not serve DHCP, so it has no reservations to manage. Pick the router that runs DHCP (usually the main router).</div>
      ` : d ? html`
        ${d.dhcp.enabled ? nothing : html`<p class="muted" role="status">The DHCP server of this router is off for its lan interface. Reservations still apply to any other interface it serves.</p>`}
        ${info ? html`<p class="muted">${info}</p>` : nothing}
        <div class="card">
          <table>
            <thead><tr><th>Name</th><th>MAC</th><th>IP</th><th>Active now</th><th><span class="sr-only">Actions</span></th></tr></thead>
            <tbody>
              ${rows.map((l) => html`<tr>
                <td>${l.name || "—"}</td><td>${l.macs.join(", ") || "—"}</td><td>${l.ip || "—"}</td><td>${this._active(l)}</td>
                <td class="actions">${l.editable ? html`
                  <button type="button" class="secondary" aria-label="Edit ${label(l)}" @click=${() => this._open(l)}>Edit</button>
                  <button type="button" class="secondary" aria-label="Delete ${label(l)}" @click=${() => this._askDelete(l)}>Delete</button>`
                  : readOnlyNote("this host has no plain MAC address (it is identified by a DUID or only a name, or uses wildcard MAC addresses).")}</td>
              </tr>`)}
            </tbody>
          </table>
          ${rows.length ? nothing : html`<p class="muted">No reservations.</p>`}
        </div>` : nothing}

      ${this._formDialog(this._form?.editing ? "Edit reservation" : "Add reservation", (f) => html`
        ${this._input(f, "name", "Name" + (f.origName ? "" : " (optional)"), {
          autofocus: true, required: !!f.origName,
          hint: f.origName ? "The router keeps the stored name when this is empty, so it can be changed but not removed." : undefined
        })}
        ${this._input(f, "macs", "MAC address", {
          required: true, readonly: f.editing,
          hint: f.editing ? "The MAC address identifies the reservation. To change it, delete the reservation and add it again." : "Separate several MAC addresses with commas."
        })}
        ${this._input(f, "ip", "IP address", { required: true, inputmode: "decimal" })}`)}

      ${this._confirmDialog("Delete reservation?", this._confirm ? `Delete the reservation of ${label(this._confirm)} (${this._confirm.ip})?` : "",
        () => void this._write("delete_static_lease", { mac: this._confirm!.macs[0] }))}
    `;
  }
}
