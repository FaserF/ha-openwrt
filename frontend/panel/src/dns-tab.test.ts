import { beforeEach, describe, expect, it } from "vitest";
import type { DnsRecord } from "../../shared/types";
import "./index";
import type { OpenWrtDnsTab } from "./dns-tab";
import { $, $$, calls, click, mockHass, mount, settle, submit, type } from "./test-helpers";

const rec = (o: Partial<DnsRecord>): DnsRecord => ({ source: "section", editable: true, type: "A", name: "nas.lan", address: "192.0.2.5", ...o });
const RECORDS: DnsRecord[] = [
  rec({}),
  rec({ type: "AAAA", name: "nas6.lan", address: "fd00::5" }),
  rec({ type: "CNAME", name: "files.lan", address: undefined, target: "nas.lan" }),
  rec({ type: "HTTPS", name: "www.example.com", address: undefined, priority: 1, target: ".", alpn: ["h2", "h3"], port: null, ipv4hint: ["192.0.2.9"], ipv6hint: [] }),
  rec({ type: "RR", name: "odd.lan", address: undefined, rrnumber: 99, hexdata: "0a0b" }),
  rec({ source: "list_option", editable: false, type: "HTTPS", name: "ro.example.com", address: undefined, priority: 1, target: ".", alpn: [], port: 8443, ipv4hint: [], ipv6hint: [] })
];

const open = async (records = RECORDS, handler?: (m: Record<string, any>) => unknown) => {
  const { hass, callWS } = mockHass(handler ?? (() => ({ records })));
  return { el: await mount<OpenWrtDnsTab>("openwrt-dns-tab", { hass, entryId: "e1" }), callWS };
};
const cells = (el: OpenWrtDnsTab) => $$(el, "tbody tr").map((r) => [...r.querySelectorAll("td")].map((td) => td.textContent!.trim()));
const button = (el: OpenWrtDnsTab, text: string) => $$(el, "button").find((b) => b.textContent!.trim() === text);
const field = (el: OpenWrtDnsTab, name: string) => $<HTMLInputElement>(el, `form [name=${name}]`)!;
const dialogOpen = (el: OpenWrtDnsTab, i = 0) => !!$$(el, "openwrt-dialog")[i].shadowRoot!.querySelector<HTMLDialogElement>("dialog")!.open;

const add = async (el: OpenWrtDnsTab, recordType: string, values: Record<string, string>) => {
  click(button(el, "Add record"));
  await settle(el);
  type(field(el, "type") as unknown as HTMLSelectElement, recordType);
  await settle(el);
  for (const [name, value] of Object.entries(values)) type(field(el, name), value);
  submit($<HTMLFormElement>(el, "form")!);
  await settle(el);
};

beforeEach(() => { document.body.innerHTML = ""; });

describe("DNS records tab", () => {
  it("renders every record type", async () => {
    const { el, callWS } = await open();
    expect(calls(callWS, "list_dns_records")[0].service_data).toEqual({ config_entry_id: "e1" });
    expect(cells(el).map((r) => r.slice(0, 3))).toEqual([
      ["A", "nas.lan", "192.0.2.5"],
      ["AAAA", "nas6.lan", "fd00::5"],
      ["CNAME", "files.lan", "nas.lan"],
      ["HTTPS", "www.example.com", "1 . alpn=h2,h3 ipv4hint=192.0.2.9"],
      ["RR", "odd.lan", "TYPE99 \\# 2 0a0b"],
      ["HTTPS", "ro.example.com", "1 . port=8443"]
    ]);
  });

  it("filters by type and by text", async () => {
    const { el } = await open();
    type($<HTMLSelectElement>(el, "select")!, "HTTPS");
    await settle(el);
    expect(cells(el).map((r) => r[1])).toEqual(["www.example.com", "ro.example.com"]);
    type($<HTMLInputElement>(el, "input[type=search]")!, "ro.");
    await settle(el);
    expect(cells(el).map((r) => r[1])).toEqual(["ro.example.com"]);
  });

  it("gives read-only records no buttons and says why", async () => {
    const { el } = await open();
    const last = $$(el, "tbody tr").slice(-1)[0];
    expect(last.querySelector("button")).toBeNull();
    expect(last.textContent).toContain("several names or is set in the dnsmasq options");
    expect($$(el, "tbody tr")[0].querySelectorAll("button")).toHaveLength(2);
  });

  it.each([
    ["A", { name: "a.lan", address: "10.0.0.1" }, { type: "A", name: "a.lan", address: "10.0.0.1" }],
    ["AAAA", { name: "a.lan", address: "fd00::1" }, { type: "AAAA", name: "a.lan", address: "fd00::1" }],
    ["CNAME", { name: "b.lan", target: "a.lan" }, { type: "CNAME", name: "b.lan", target: "a.lan" }],
    ["RR", { name: "c.lan", rrnumber: "99", hexdata: "0a0b" }, { type: "RR", name: "c.lan", rrnumber: 99, hexdata: "0a0b" }]
  ])("builds the %s payload", async (type_, values, expected) => {
    const { el, callWS } = await open([]);
    await add(el, type_, values);
    expect(calls(callWS, "set_dns_record")[0].service_data).toEqual({ config_entry_id: "e1", ...expected });
    expect(calls(callWS, "list_dns_records")).toHaveLength(2);
    expect(dialogOpen(el)).toBe(false);
  });

  it("builds the HTTPS payload from alpn checkboxes and hints", async () => {
    const { el, callWS } = await open([]);
    click(button(el, "Add record"));
    await settle(el);
    type(field(el, "type") as unknown as HTMLSelectElement, "HTTPS");
    await settle(el);
    expect(field(el, "alpn-h2").checked && field(el, "alpn-h3").checked).toBe(true);
    field(el, "alpn-h3").dispatchEvent(new Event("change"));
    await settle(el);
    type(field(el, "name"), "www.example.com");
    type(field(el, "ipv4hint"), "192.0.2.9, 192.0.2.10");
    submit($<HTMLFormElement>(el, "form")!);
    await settle(el);
    expect(calls(callWS, "set_dns_record")[0].service_data).toEqual({
      config_entry_id: "e1", type: "HTTPS", name: "www.example.com", priority: 1, target: ".",
      alpn: ["h2"], ipv4hint: ["192.0.2.9", "192.0.2.10"], ipv6hint: []
    });
  });

  it("edits a record in place, with its type and name read-only", async () => {
    const { el, callWS } = await open();
    click($<HTMLButtonElement>(el, 'button[aria-label="Edit HTTPS www.example.com"]'));
    await settle(el);
    expect(field(el, "type").hasAttribute("disabled")).toBe(true);
    expect(field(el, "name").readOnly).toBe(true);
    expect(field(el, "ipv4hint").value).toBe("192.0.2.9");
    type(field(el, "port"), "8443");
    submit($<HTMLFormElement>(el, "form")!);
    await settle(el);
    expect(calls(callWS, "set_dns_record")[0].service_data).toEqual({
      config_entry_id: "e1", type: "HTTPS", name: "www.example.com", priority: 1, target: ".",
      alpn: ["h2", "h3"], port: 8443, ipv4hint: ["192.0.2.9"], ipv6hint: []
    });
  });

  it("keeps the record type number of an RR read-only while editing", async () => {
    const { el, callWS } = await open();
    click($<HTMLButtonElement>(el, 'button[aria-label="Edit RR odd.lan"]'));
    await settle(el);
    expect(field(el, "rrnumber").readOnly).toBe(true);
    type(field(el, "hexdata"), "0c0d");
    submit($<HTMLFormElement>(el, "form")!);
    await settle(el);
    expect(calls(callWS, "set_dns_record")[0].service_data).toEqual({
      config_entry_id: "e1", type: "RR", name: "odd.lan", rrnumber: 99, hexdata: "0c0d"
    });
  });

  it.each([
    ["CNAME files.lan", { type: "CNAME", name: "files.lan" }],
    ["RR odd.lan", { type: "RR", name: "odd.lan", rrnumber: 99 }]
  ])("deletes %s by its key, only after confirmation and without asking for a response", async (label, key) => {
    const { el, callWS } = await open();
    click($<HTMLButtonElement>(el, `button[aria-label="Delete ${label}"]`));
    await settle(el);
    expect(calls(callWS, "delete_dns_record")).toHaveLength(0);
    expect(dialogOpen(el, 1)).toBe(true);
    click($(el, "button.danger"));
    await settle(el);
    const [call] = calls(callWS, "delete_dns_record");
    expect(call.service_data).toEqual({ config_entry_id: "e1", ...key });
    expect(call).not.toHaveProperty("return_response");
    expect(calls(callWS, "list_dns_records")).toHaveLength(2);
  });

  it("keeps the form open and shows the error when saving fails", async () => {
    const { el } = await open([], (m) => {
      if (m.service === "set_dns_record") throw { code: "service_validation_error", message: "Validation error: edit it in LuCI" };
      return { records: [] };
    });
    await add(el, "A", { name: "a.lan", address: "10.0.0.1" });
    expect($(el, "form [role=alert]")!.textContent).toBe("edit it in LuCI");
    expect(dialogOpen(el)).toBe(true);
  });
});

describe("DNS records tab safeguards", () => {
  it("says why a record is read-only in visible text and names the actions column", async () => {
    const { el } = await open();
    expect($$(el, "tbody tr").slice(-1)[0].textContent).toContain("Read-only: this record has several names or is set in the dnsmasq options. Edit it in LuCI.");
    expect($(el, "thead th:last-child .sr-only")!.textContent).toBe("Actions");
  });

  it("refuses to add a record whose type and name exist, ignoring case and a trailing dot", async () => {
    const { el, callWS } = await open();
    await add(el, "A", { name: "NAS.lan.", address: "192.0.2.77" });
    expect($(el, "form [role=alert]")!.textContent).toBe("nas.lan already has a record of type A. Edit it instead of adding it again.");
    expect(calls(callWS, "set_dns_record")).toHaveLength(0);
    expect(dialogOpen(el)).toBe(true);
  });

  it.each([
    ["AAAA", { name: "nas6.lan", address: "2001:db8::77" }, "nas6.lan already has a record of type AAAA."],
    ["CNAME", { name: "files.lan", target: "other.lan" }, "files.lan already has a record of type CNAME."]
  ])("names the type of the existing %s record", async (type_, values, message) => {
    const { el, callWS } = await open();
    await add(el, type_, values);
    expect($(el, "form [role=alert]")!.textContent).toContain(message);
    expect(calls(callWS, "set_dns_record")).toHaveLength(0);
  });

  it("allows the same name with another type", async () => {
    const { el, callWS } = await open();
    await add(el, "AAAA", { name: "nas.lan", address: "2001:db8::77" });
    expect(calls(callWS, "set_dns_record")).toHaveLength(1);
  });

  it("tells raw records of one name apart by their type number", async () => {
    const { el, callWS } = await open();
    await add(el, "RR", { name: "odd.lan", rrnumber: "99", hexdata: "0a0b" });
    expect(calls(callWS, "set_dns_record")).toHaveLength(0);
    click(button(el, "Cancel"));
    await settle(el);
    await add(el, "RR", { name: "odd.lan", rrnumber: "100", hexdata: "0a0b" });
    expect(calls(callWS, "set_dns_record")).toHaveLength(1);
  });
});

describe("DNS records tab with the final actions", () => {
  const readOnly = (o: Partial<DnsRecord>) => rec({ editable: false, ...o });

  it("lists read-only name overrides, one row per name, without buttons", async () => {
    const records = [
      readOnly({ name: "a.lan", address: "192.0.2.21" }),
      readOnly({ name: "b.lan", address: "192.0.2.21" }),
      readOnly({ source: "list_option", name: "c.lan", address: "2001:db8::21", type: "AAAA" })
    ];
    const { el } = await open(records);
    expect(cells(el).map((r) => r.slice(0, 3))).toEqual([
      ["A", "a.lan", "192.0.2.21"], ["A", "b.lan", "192.0.2.21"], ["AAAA", "c.lan", "2001:db8::21"]
    ]);
    expect($$(el, "tbody button")).toHaveLength(0);
    expect($$(el, "tbody tr").every((r) => r.textContent!.includes("Read-only: this record"))).toBe(true);
  });

  it("shows a raw record whose type is not a number as stored, read-only", async () => {
    const { el } = await open([readOnly({ type: "RR", name: "odd.lan", address: undefined, rrnumber: "TYPEabc", hexdata: "0a0b" })]);
    expect(cells(el)[0].slice(0, 3)).toEqual(["RR", "odd.lan", "TYPEabc \\# 2 0a0b"]);
    expect($$(el, "tbody button")).toHaveLength(0);
  });

  it("refuses to add over a read-only record and says to change it in LuCI", async () => {
    const { el, callWS } = await open([readOnly({})]);
    await add(el, "A", { name: "nas.lan", address: "192.0.2.77" });
    expect($(el, "form [role=alert]")!.textContent).toBe("nas.lan already has a record of type A that cannot be changed here. Change it in LuCI instead.");
    expect(calls(callWS, "set_dns_record")).toHaveLength(0);
  });

  it("does not suggest type 65 for a raw record", async () => {
    const { el } = await open([]);
    click(button(el, "Add record"));
    await settle(el);
    type(field(el, "type") as unknown as HTMLSelectElement, "RR");
    await settle(el);
    expect($(el, "form")!.textContent).not.toMatch(/\b65\b/);
  });

  it.each([
    "These data are an HTTPS record. Use the HTTPS type, so that it can be edited as fields.",
    "dnsmasq answers record type 16 itself, so a raw record of that type is not accepted.",
    "This record is too long: dnsmasq reads at most about 1000 characters of a record's line in its config. Use fewer values or shorter data."
  ])("shows the refusal of a raw record inline: %s", async (message) => {
    const { el } = await open([], (m) => {
      if (m.service === "set_dns_record") throw { code: "service_validation_error", message: "Validation error: " + message };
      return { records: [] };
    });
    await add(el, "RR", { name: "c.lan", rrnumber: "99", hexdata: "0a0b" });
    expect($(el, "form [role=alert]")!.textContent).toBe(message);
    expect(dialogOpen(el)).toBe(true);
  });
});

describe("DNS records tab review fixes", () => {
  it.each([
    ["A nas.lan", "address"],
    ["CNAME files.lan", "target"],
    ["HTTPS www.example.com", "priority"],
    ["RR odd.lan", "hexdata"]
  ])("starts an edit of %s on its first editable field, %s", async (label, first) => {
    const { el } = await open();
    click($<HTMLButtonElement>(el, 'button[aria-label="Edit ' + label + '"]'));
    await settle(el);
    expect($$(el, "form [autofocus]").map((i) => i.getAttribute("name"))).toEqual([first]);
  });

  it("starts an add on the name", async () => {
    const { el } = await open([]);
    click(button(el, "Add record"));
    await settle(el);
    expect($$(el, "form [autofocus]").map((i) => i.getAttribute("name"))).toEqual(["name"]);
  });

  it("links the hint of a field to it with aria-describedby, outside the label", async () => {
    const { el } = await open();
    click($<HTMLButtonElement>(el, 'button[aria-label="Edit RR odd.lan"]'));
    await settle(el);
    const input = field(el, "rrnumber");
    const hint = $(el, "#" + input.getAttribute("aria-describedby"))!;
    expect(hint.textContent).toContain("1 to 65535");
    expect(input.closest("label")!.contains(hint)).toBe(false);
  });

  it("sends a record without asking for a response and moves the focus to Add after a delete", async () => {
    let records = RECORDS;
    const { el, callWS } = await open(RECORDS, (m) => {
      if (m.service === "delete_dns_record") records = records.filter((r) => r.name !== "files.lan");
      return { records };
    });
    await add(el, "A", { name: "new.lan", address: "192.0.2.78" });
    expect(calls(callWS, "set_dns_record")[0]).not.toHaveProperty("return_response");
    click($<HTMLButtonElement>(el, 'button[aria-label="Delete CNAME files.lan"]'));
    await settle(el);
    click($(el, "button.danger"));
    await settle(el);
    expect(el.shadowRoot!.activeElement?.id).toBe("add");
  });
});
