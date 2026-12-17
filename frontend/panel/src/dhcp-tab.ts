import { html, nothing } from "lit";
import { customElement, state } from "lit/decorators.js";
import type { StaticLease, StaticLeases } from "../../shared/types";
import { ActionTab, readOnlyNote } from "./action-tab";
import { panelStyles } from "./styles";

/**
 * `editing`: an existing reservation, whose MAC addresses (its identity) cannot change.
 * `hadName`: it has a name, which the router keeps when none is sent, so it cannot be removed.
 */
interface Draft { editing: boolean; hadName: boolean; name: string; macs: string; ip: string }

const label = (l: StaticLease) => l.name || l.macs.join(", ");
const normMac = (m: string) => m.toLowerCase().replace(/-/g, ":");
const macList = (s: string) => s.split(/[\s,]+/).filter(Boolean).map(normMac);

@customElement("openwrt-dhcp-tab")
export class OpenWrtDhcpTab extends ActionTab<StaticLeases, StaticLease, Draft> {
  @state() private _filter = "";

  protected readonly _listService = "list_static_leases";

  static styles = [panelStyles];

  protected _submit(): void {
    const f = this._form!;
    const macs = macList(f.macs);
    const clash = f.editing ? undefined : this._data?.leases.find((l) => l.editable && l.macs.some((m) => macs.includes(normMac(m))));
    if (clash) {
      this._dialogError = `A reservation for ${label(clash)} already exists. Edit it instead of adding it again.`;
      return;
    }
    void this._write("set_static_lease", { mac: macs, ip: f.ip.trim(), ...(f.name.trim() ? { name: f.name.trim() } : {}) });
  }

  private _open(l?: StaticLease): void {
    this._openForm({ editing: !!l, hadName: !!l?.name, name: l?.name ?? "", macs: l?.macs.join(", ") ?? "", ip: l?.ip ?? "" });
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
        ${nothingToManage ? nothing : html`<button type="button" ?disabled=${!d} @click=${() => this._open()}>Add reservation</button>`}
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
                  : readOnlyNote("This host has no plain MAC address (it is identified by a DUID or only a name, or uses wildcard MAC addresses): edit it in LuCI.")}</td>
              </tr>`)}
            </tbody>
          </table>
          ${rows.length ? nothing : html`<p class="muted">No reservations.</p>`}
        </div>` : nothing}

      ${this._formDialog(this._form?.editing ? "Edit reservation" : "Add reservation", (f) => html`
        <label>Name${f.hadName ? "" : " (optional)"}
          <input name="name" autocomplete="off" autofocus ?required=${f.hadName} .value=${f.name} @input=${this._field("name")} />
          ${f.hadName ? html`<span class="muted">The router keeps the stored name when this is empty, so it can be changed but not removed.</span>` : nothing}
        </label>
        <label>MAC address
          <input name="macs" required autocomplete="off" ?readonly=${f.editing} .value=${f.macs} @input=${this._field("macs")} />
          <span class="muted">${f.editing ? "The MAC address identifies the reservation. To change it, delete the reservation and add it again." : "Separate several MAC addresses with commas."}</span>
        </label>
        <label>IP address
          <input name="ip" required autocomplete="off" inputmode="decimal" .value=${f.ip} @input=${this._field("ip")} />
        </label>`)}

      ${this._confirmDialog("Delete reservation?", this._confirm ? `Delete the reservation of ${label(this._confirm)} (${this._confirm.ip})?` : "",
        () => void this._write("delete_static_lease", { mac: this._confirm!.macs[0] }, false))}
    `;
  }
}
