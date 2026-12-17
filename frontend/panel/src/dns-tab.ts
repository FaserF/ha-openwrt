import { LitElement, css, html, nothing } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import type { DnsRecord, DnsType, HassLike } from "../../shared/types";
import { callAction, errMsg } from "./actions";
import { confirmDialog } from "./dialog";
import { panelStyles } from "./styles";

const TYPES: DnsType[] = ["A", "AAAA", "CNAME", "HTTPS", "RR"];
const ALPN = ["h2", "h3"];

/** Form state: every field is text (or a list) as typed; `payload` turns it into action data. */
interface Draft {
  editing: boolean; type: DnsType; name: string; address: string; target: string; priority: string;
  alpn: string[]; port: string; ipv4hint: string; ipv6hint: string; rrnumber: string; hexdata: string;
}

const blank = (type: DnsType = "A"): Draft => ({
  editing: false, type, name: "", address: "", target: "", priority: "1", alpn: [...ALPN], port: "", ipv4hint: "", ipv6hint: "", rrnumber: "", hexdata: ""
});

const toDraft = (r: DnsRecord): Draft => ({
  ...blank(r.type), editing: true, name: r.name, address: r.address ?? "", target: r.target ?? "",
  priority: String(r.priority ?? 1), alpn: r.alpn ?? [], port: r.port == null ? "" : String(r.port),
  ipv4hint: (r.ipv4hint ?? []).join(", "), ipv6hint: (r.ipv6hint ?? []).join(", "),
  rrnumber: r.rrnumber == null ? "" : String(r.rrnumber), hexdata: r.hexdata ?? ""
});

/** What identifies a record on the router; the delete action takes exactly this. */
const recordKey = (r: DnsRecord) => ({ type: r.type, name: r.name, ...(r.type === "RR" ? { rrnumber: r.rrnumber } : {}) });

const list = (s: string) => s.split(/[\s,]+/).filter(Boolean);

/** Optional values (port, hints) are omitted when empty, so an edit replaces the record as a whole. */
export function payload(d: Draft): Record<string, unknown> {
  const base = { type: d.type, name: d.name.trim() };
  switch (d.type) {
    case "A":
    case "AAAA":
      return { ...base, address: d.address.trim() };
    case "CNAME":
      return { ...base, target: d.target.trim() };
    case "HTTPS":
      return {
        ...base, priority: Number(d.priority), target: d.target.trim() || ".", alpn: d.alpn,
        ...(d.port.trim() ? { port: Number(d.port) } : {}),
        ipv4hint: list(d.ipv4hint), ipv6hint: list(d.ipv6hint)
      };
    case "RR":
      return { ...base, rrnumber: Number(d.rrnumber), hexdata: d.hexdata.trim() };
  }
}

function summary(r: DnsRecord): string {
  switch (r.type) {
    case "A":
    case "AAAA":
      return r.address ?? "";
    case "CNAME":
      return r.target ?? "";
    case "HTTPS":
      return [
        r.priority, r.target,
        r.alpn?.length ? `alpn=${r.alpn.join(",")}` : "", r.port != null ? `port=${r.port}` : "",
        r.ipv4hint?.length ? `ipv4hint=${r.ipv4hint.join(",")}` : "", r.ipv6hint?.length ? `ipv6hint=${r.ipv6hint.join(",")}` : ""
      ].filter((p) => p !== "").join(" ");
    default:
      return `TYPE${r.rrnumber} \\# ${(r.hexdata ?? "").length / 2} ${r.hexdata}`;
  }
}

@customElement("openwrt-dns-tab")
export class OpenWrtDnsTab extends LitElement {
  @property({ attribute: false }) public hass?: HassLike;
  @property() public entryId = "";
  @state() private _records?: DnsRecord[];
  @state() private _error = "";
  @state() private _filter = "";
  @state() private _type = "";
  @state() private _form?: Draft;
  @state() private _confirm?: DnsRecord;
  @state() private _dialogError = "";
  @state() private _busy = false;

  static styles = [panelStyles, css`.value { font-family: var(--code-font-family, monospace); word-break: break-all; }`];

  protected willUpdate(changed: Map<string, unknown>): void {
    if (changed.has("entryId")) this._records = undefined; // never show one router's list under another
  }

  protected updated(changed: Map<string, unknown>): void {
    if (changed.has("entryId") && this.entryId && this.hass) void this._load();
  }

  private async _load(): Promise<void> {
    const id = this.entryId;
    try {
      const res = await callAction<{ records: DnsRecord[] }>(this.hass!, "list_dns_records", id);
      if (id !== this.entryId) return; // the router changed while loading
      this._records = res.records;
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
    void this._write("set_dns_record", payload(this._form!), true);
  };

  private _open(r?: DnsRecord): void {
    this._dialogError = "";
    this._form = r ? toDraft(r) : blank();
  }

  private _field = (key: keyof Draft) => (e: Event) => {
    this._form = { ...this._form!, [key]: (e.target as HTMLInputElement).value };
  };

  private _toggleAlpn(value: string): void {
    const f = this._form!;
    this._form = { ...f, alpn: f.alpn.includes(value) ? f.alpn.filter((a) => a !== value) : [...f.alpn, value] };
  }

  private _closeDialogs = (): void => {
    this._form = this._confirm = undefined;
  };

  private _text(f: Draft, key: keyof Draft, text: string, extra: { required?: boolean; readonly?: boolean; hint?: string; placeholder?: string; type?: string } = {}) {
    return html`<label>${text}
      <input name=${key} type=${extra.type ?? "text"} autocomplete="off" ?autofocus=${key === "name" && !extra.readonly} ?required=${extra.required} ?readonly=${extra.readonly} placeholder=${extra.placeholder ?? ""} .value=${f[key] as string} @input=${this._field(key)} />
      ${extra.hint ? html`<span class="muted">${extra.hint}</span>` : nothing}
    </label>`;
  }

  private _fields(f: Draft) {
    switch (f.type) {
      case "A":
      case "AAAA":
        return this._text(f, "address", "Address", { required: true });
      case "CNAME":
        return this._text(f, "target", "Target host name", { required: true });
      case "HTTPS":
        return html`
          <div class="row">
            ${this._text(f, "priority", "Priority", { required: true, type: "number" })}
            ${this._text(f, "port", "Port (optional)", { type: "number" })}
          </div>
          ${this._text(f, "target", "Target", { placeholder: ".", hint: "Leave as . to use the record's own name." })}
          <fieldset><legend>ALPN</legend>
            <div class="row">${ALPN.map((a) => html`<label class="inline"><input type="checkbox" name="alpn-${a}" .checked=${f.alpn.includes(a)} @change=${() => this._toggleAlpn(a)} />${a}</label>`)}</div>
          </fieldset>
          ${this._text(f, "ipv4hint", "IPv4 hints (optional)", { placeholder: "192.0.2.9, 192.0.2.10" })}
          ${this._text(f, "ipv6hint", "IPv6 hints (optional)", { placeholder: "fd00::9" })}`;
      default:
        return html`
          ${this._text(f, "rrnumber", "Record type number", { required: true, readonly: f.editing, type: "number", hint: "For example 65 for HTTPS, 99 for SPF." })}
          ${this._text(f, "hexdata", "Data (hex)", { required: true })}`;
    }
  }

  protected render() {
    const q = this._filter.trim().toLowerCase();
    const rows = (this._records ?? []).filter(
      (r) => (!this._type || r.type === this._type) && (!q || r.name.toLowerCase().includes(q) || summary(r).toLowerCase().includes(q))
    );
    const f = this._form;
    return html`
      ${this._error ? html`<div class="err" role="alert">${this._error}</div>` : nothing}
      ${this._records ? html`
        <div class="toolbar">
          <label class="grow">Filter records
            <input type="search" placeholder="Name or value" .value=${this._filter} @input=${(e: Event) => (this._filter = (e.target as HTMLInputElement).value)} />
          </label>
          <label>Type
            <select @change=${(e: Event) => (this._type = (e.target as HTMLSelectElement).value)}>
              <option value="">All types</option>
              ${TYPES.map((t) => html`<option value=${t} ?selected=${this._type === t}>${t}</option>`)}
            </select>
          </label>
          <button type="button" @click=${() => this._open()}>Add record</button>
          <button type="button" class="secondary" @click=${this._load}>Refresh</button>
        </div>
        <div class="card">
          <table>
            <thead><tr><th>Type</th><th>Name</th><th>Value</th><th></th></tr></thead>
            <tbody>
              ${rows.map((r) => html`<tr>
                <td>${r.type}</td><td>${r.name}</td><td class="value">${summary(r)}</td>
                <td class="actions">${r.editable ? html`
                  <button type="button" class="secondary" aria-label="Edit ${r.type} ${r.name}" @click=${() => this._open(r)}>Edit</button>
                  <button type="button" class="secondary" aria-label="Delete ${r.type} ${r.name}" @click=${() => { this._dialogError = ""; this._confirm = r; }}>Delete</button>`
                  : html`<span class="muted" title="Edit it in LuCI">Read-only</span>`}</td>
              </tr>`)}
            </tbody>
          </table>
          ${rows.length ? nothing : html`<p class="muted">No records.</p>`}
        </div>` : nothing}

      <openwrt-dialog .open=${!!f} heading=${f?.editing ? "Edit DNS record" : "Add DNS record"} @close=${this._closeDialogs}>
        ${f ? html`<form @submit=${this._save}>
          <label>Type
            <select name="type" ?disabled=${f.editing} @change=${this._field("type")}>
              ${TYPES.map((t) => html`<option value=${t} ?selected=${f.type === t}>${t}</option>`)}
            </select>
          </label>
          ${this._text(f, "name", "Name", { required: true, readonly: f.editing, placeholder: "host.example.com" })}
          ${f.editing ? html`<p class="muted">The type and name identify the record. To change them, delete the record and add it again.</p>` : nothing}
          ${this._fields(f)}
          ${this._dialogError ? html`<div class="err" role="alert">${this._dialogError}</div>` : nothing}
          <div class="buttons">
            <button type="button" class="secondary" @click=${this._closeDialogs}>Cancel</button>
            <button type="submit" ?disabled=${this._busy}>Save</button>
          </div>
        </form>` : nothing}
      </openwrt-dialog>

      ${confirmDialog({
        open: !!this._confirm, heading: "Delete DNS record?", busy: this._busy, error: this._dialogError,
        message: this._confirm ? `Delete the ${this._confirm.type} record ${this._confirm.name}?` : "",
        onConfirm: () => void this._write("delete_dns_record", recordKey(this._confirm!), false),
        onClose: this._closeDialogs
      })}
    `;
  }
}
