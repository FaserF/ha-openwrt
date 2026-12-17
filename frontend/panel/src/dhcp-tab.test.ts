import { beforeEach, describe, expect, it } from "vitest";
import type { StaticLeases } from "../../shared/types";
import "./index";
import type { OpenWrtDhcpTab } from "./dhcp-tab";
import { $, $$, calls, click, mockHass, mount, settle, submit, type } from "./test-helpers";

const lease = (o = {}) => ({ macs: ["aa:bb:cc:dd:ee:ff"], ip: "192.0.2.50", name: "nas", dns: false, leasetime: null, editable: true, active: null, ...o });
const TV = lease({ name: "tv", ip: "192.0.2.60", macs: ["11:22:33:44:55:66", "00:11:22:33:44:67"] });
const data = (leases: unknown[], enabled = true): StaticLeases => ({
  dhcp: { enabled, subnet: "192.0.2.0/24", pool_start: "192.0.2.100", pool_end: "192.0.2.250" },
  leases: leases as StaticLeases["leases"]
});

const open = async (handler: (m: Record<string, any>) => unknown) => {
  const { hass, callWS } = mockHass(handler);
  return { el: await mount<OpenWrtDhcpTab>("openwrt-dhcp-tab", { hass, entryId: "e1" }), callWS };
};
const cells = (el: OpenWrtDhcpTab) => $$(el, "tbody tr").map((r) => [...r.querySelectorAll("td")].map((td) => td.textContent!.trim()));
const button = (el: OpenWrtDhcpTab, text: string) => $$(el, "button").find((b) => b.textContent!.trim() === text);
/** Dialog 0 is the form, dialog 1 the delete confirmation. */
const dialogOpen = (el: OpenWrtDhcpTab, i = 0) => !!$$(el, "openwrt-dialog")[i].shadowRoot!.querySelector<HTMLDialogElement>("dialog")!.open;
const field = (el: OpenWrtDhcpTab, name: string) => $<HTMLInputElement>(el, `form input[name=${name}]`)!;

beforeEach(() => { document.body.innerHTML = ""; });

describe("DHCP reservations tab", () => {
  it("lists reservations and the live IP when it differs", async () => {
    const { el, callWS } = await open(() => data([
      lease(),
      lease({ name: "tv", ip: "192.0.2.60", macs: ["11:22:33:44:55:66", "00:11:22:33:44:67"], active: { ip: "192.0.2.200", expires: null } }),
      lease({ name: "pc", ip: "192.0.2.70", macs: ["02:00:00:00:00:09"], active: { ip: "192.0.2.70", expires: 1 } })
    ]));
    expect(calls(callWS, "list_static_leases")[0].service_data).toEqual({ config_entry_id: "e1" });
    const rows = cells(el);
    expect(rows[0].slice(0, 4)).toEqual(["nas", "aa:bb:cc:dd:ee:ff", "192.0.2.50", "No"]);
    expect(rows[1].slice(1, 4)).toEqual(["11:22:33:44:55:66, 00:11:22:33:44:67", "192.0.2.60", "Yes, live IP 192.0.2.200"]);
    expect(rows[2][3]).toBe("Yes");
  });

  it("filters by name, IP or MAC", async () => {
    const { el } = await open(() => data([lease(), lease({ name: "tv", ip: "192.0.2.60", macs: ["11:22:33:44:55:66"] })]));
    type($<HTMLInputElement>(el, "input[type=search]")!, "55:66");
    await settle(el);
    expect(cells(el).map((r) => r[0])).toEqual(["tv"]);
  });

  it("explains that a router without DHCP has nothing to manage", async () => {
    const { el } = await open(() => data([], false));
    expect($(el, "table")).toBeNull();
    expect(button(el, "Add reservation")).toBeUndefined();
    expect(el.shadowRoot!.textContent).toContain("does not serve DHCP");
  });

  it("adds a reservation with set_static_lease, closes the dialog and re-lists", async () => {
    const { el, callWS } = await open(() => data([]));
    click(button(el, "Add reservation"));
    await settle(el);
    expect(dialogOpen(el)).toBe(true);
    type(field(el, "name"), "printer");
    type(field(el, "macs"), "02:00:00:00:00:01, 02:00:00:00:00:02");
    type(field(el, "ip"), " 192.0.2.20 ");
    submit($<HTMLFormElement>(el, "form")!);
    await settle(el);
    const [call] = calls(callWS, "set_static_lease");
    expect(call.domain).toBe("openwrt");
    expect(call.service_data).toEqual({ config_entry_id: "e1", mac: ["02:00:00:00:00:01", "02:00:00:00:00:02"], ip: "192.0.2.20", name: "printer" });
    expect(call).not.toHaveProperty("return_response");
    expect(calls(callWS, "list_static_leases")).toHaveLength(2);
    expect(dialogOpen(el)).toBe(false);
  });

  it("edits a reservation with its full MAC set and the MAC read-only", async () => {
    const { el, callWS } = await open(() => data([TV]));
    click($<HTMLButtonElement>(el, 'button[aria-label="Edit tv"]'));
    await settle(el);
    expect(field(el, "ip").value).toBe("192.0.2.60");
    expect(field(el, "macs").readOnly).toBe(true);
    type(field(el, "ip"), "192.0.2.61");
    submit($<HTMLFormElement>(el, "form")!);
    await settle(el);
    expect(calls(callWS, "set_static_lease")[0].service_data).toEqual({
      config_entry_id: "e1", mac: ["11:22:33:44:55:66", "00:11:22:33:44:67"], ip: "192.0.2.61"
    });
  });

  it("sends the name of an edit only when it changed", async () => {
    const { el, callWS } = await open(() => data([TV]));
    click($<HTMLButtonElement>(el, 'button[aria-label="Edit tv"]'));
    await settle(el);
    type(field(el, "name"), "living-room-tv");
    submit($<HTMLFormElement>(el, "form")!);
    await settle(el);
    expect(calls(callWS, "set_static_lease")[0].service_data).toMatchObject({ name: "living-room-tv" });
  });

  it("lets the MAC be typed when adding", async () => {
    const { el } = await open(() => data([]));
    click(button(el, "Add reservation"));
    await settle(el);
    expect(field(el, "macs").readOnly).toBe(false);
  });

  it("deletes by the first MAC, only after confirmation and without asking for a response", async () => {
    const { el, callWS } = await open(() => data([TV]));
    click($<HTMLButtonElement>(el, 'button[aria-label="Delete tv"]'));
    await settle(el);
    expect(calls(callWS, "delete_static_lease")).toHaveLength(0);
    expect(dialogOpen(el, 1)).toBe(true);
    click($(el, "button.danger"));
    await settle(el);
    const [call] = calls(callWS, "delete_static_lease");
    expect(call.service_data).toEqual({ config_entry_id: "e1", mac: "11:22:33:44:55:66" });
    expect(call).not.toHaveProperty("return_response");
    expect(calls(callWS, "list_static_leases")).toHaveLength(2);
    expect(dialogOpen(el, 1)).toBe(false);
  });

  it("keeps the form open and shows the error when saving fails", async () => {
    const { el } = await open((m) => {
      if (m.service === "set_static_lease") throw { code: "service_validation_error", message: "Validation error: IP already used" };
      return data([]);
    });
    click(button(el, "Add reservation"));
    await settle(el);
    type(field(el, "macs"), "02:00:00:00:00:01");
    type(field(el, "ip"), "192.0.2.20");
    submit($<HTMLFormElement>(el, "form")!);
    await settle(el);
    expect($(el, "form [role=alert]")!.textContent).toBe("IP already used");
    expect(dialogOpen(el)).toBe(true);
  });

  it("drops the previous router's list when the router changes", async () => {
    const { el } = await open((m) => {
      if (m.service_data.config_entry_id === "e2") throw { code: "home_assistant_error", message: "Router unreachable" };
      return data([lease()]);
    });
    expect(cells(el)).toHaveLength(1);
    el.entryId = "e2";
    await settle(el);
    expect($(el, "table")).toBeNull();
    expect($(el, "[role=alert]")!.textContent).toBe("Router unreachable");
  });

  it("shows the error when listing fails", async () => {
    const { el } = await open(() => { throw { code: "home_assistant_error", message: "Router unreachable" }; });
    expect($(el, "[role=alert]")!.textContent).toBe("Router unreachable");
  });
});

describe("dialog dismissal", () => {
  it("drops the form when the dialog is closed natively (Escape)", async () => {
    const { el } = await open(() => data([]));
    click(button(el, "Add reservation"));
    await settle(el);
    $$(el, "openwrt-dialog")[0].shadowRoot!.querySelector("dialog")!.dispatchEvent(new Event("close"));
    await settle(el);
    expect($(el, "form")).toBeNull();
    expect(dialogOpen(el)).toBe(false);
  });
});

describe("DHCP reservations tab safeguards", () => {
  it("refuses to add a MAC that already has a reservation", async () => {
    const { el, callWS } = await open(() => data([TV]));
    click(button(el, "Add reservation"));
    await settle(el);
    type(field(el, "macs"), "02:00:00:00:00:05, 00:11:22:33:44:67");
    type(field(el, "ip"), "192.0.2.80");
    submit($<HTMLFormElement>(el, "form")!);
    await settle(el);
    expect($(el, "form [role=alert]")!.textContent).toBe("A reservation for tv already exists. Edit it instead of adding it again.");
    expect(calls(callWS, "set_static_lease")).toHaveLength(0);
    expect(dialogOpen(el)).toBe(true);
  });

  it("recognises an existing MAC written with dashes", async () => {
    const { el, callWS } = await open(() => data([TV]));
    click(button(el, "Add reservation"));
    await settle(el);
    type(field(el, "macs"), "11-22-33-44-55-66");
    type(field(el, "ip"), "192.0.2.80");
    submit($<HTMLFormElement>(el, "form")!);
    await settle(el);
    expect(calls(callWS, "set_static_lease")).toHaveLength(0);
  });

  it("requires the name of a reservation that has one, because the router keeps it when none is sent", async () => {
    const { el } = await open(() => data([TV, lease({ name: "", macs: ["02:00:00:00:00:07"] })]));
    click($<HTMLButtonElement>(el, 'button[aria-label="Edit tv"]'));
    await settle(el);
    expect(field(el, "name").required).toBe(true);
    expect($(el, "form")!.textContent).toContain("can be changed but not removed");
    click(button(el, "Cancel"));
    await settle(el);
    click($<HTMLButtonElement>(el, 'button[aria-label="Edit 02:00:00:00:00:07"]'));
    await settle(el);
    expect(field(el, "name").required).toBe(false);
  });

  it("asks for confirmation in an alert dialog and keeps it open when the delete fails", async () => {
    const { el } = await open((m) => {
      if (m.service === "delete_static_lease") throw { code: "home_assistant_error", message: "Router has unsaved changes" };
      return data([TV]);
    });
    click($<HTMLButtonElement>(el, 'button[aria-label="Delete tv"]'));
    await settle(el);
    const confirm = $$(el, "openwrt-dialog")[1].shadowRoot!.querySelector("dialog")!;
    expect(confirm.getAttribute("role")).toBe("alertdialog");
    expect($$(el, "openwrt-dialog")[0].shadowRoot!.querySelector("dialog")!.getAttribute("role")).toBeNull();
    click($(el, "button.danger"));
    await settle(el);
    expect($$(el, "openwrt-dialog")[1].querySelector("[role=alert]")!.textContent).toBe("Router has unsaved changes");
    expect(dialogOpen(el, 1)).toBe(true);
  });

  it("names the actions column for screen readers", async () => {
    const { el } = await open(() => data([TV]));
    expect($(el, "thead th:last-child .sr-only")!.textContent).toBe("Actions");
  });
});

describe("DHCP reservations tab with the final actions", () => {
  it("gives a host that a MAC cannot identify no buttons and says why", async () => {
    const duid = lease({ name: "printer", macs: [], ip: "192.0.2.90", editable: false });
    const { el } = await open(() => data([TV, duid]));
    const row = $$(el, "tbody tr")[1];
    expect(row.querySelector("button")).toBeNull();
    expect(row.textContent).toContain("Read-only: this host has no plain MAC address");
    expect(row.textContent).toContain("DUID");
    expect(row.textContent).toContain("Edit it in LuCI.");
    expect($$(el, "tbody tr")[0].querySelectorAll("button")).toHaveLength(2);
  });

  it("refuses to add a MAC that a read-only host holds and says to change it in LuCI", async () => {
    const mixed = lease({ name: "mixed", macs: ["00:11:22:33:44:01", "*:*:*:*:*:55"], editable: false });
    const { el, callWS } = await open(() => data([mixed]));
    click(button(el, "Add reservation"));
    await settle(el);
    type(field(el, "macs"), "00:11:22:33:44:01");
    type(field(el, "ip"), "192.0.2.80");
    submit($<HTMLFormElement>(el, "form")!);
    await settle(el);
    expect($(el, "form [role=alert]")!.textContent).toBe("A reservation for mixed already exists and cannot be changed here. Change it in LuCI instead.");
    expect(calls(callWS, "set_static_lease")).toHaveLength(0);
  });

  it("shows an IP that is not an address as stored", async () => {
    const { el } = await open(() => data([lease({ name: "blocked", ip: "ignore" })]));
    expect(cells(el)[0].slice(0, 3)).toEqual(["blocked", "aa:bb:cc:dd:ee:ff", "ignore"]);
  });

  it.each([
    ["a router with no netmask", { subnet: null, pool_start: null, pool_end: null }, ""],
    ["a pool without an end", { subnet: "192.0.2.0/24", pool_start: "192.0.2.100", pool_end: null }, "Subnet 192.0.2.0/24"],
    ["a subnet and a pool", { subnet: "192.0.2.0/24", pool_start: "192.0.2.100", pool_end: "192.0.2.249" }, "Subnet 192.0.2.0/24 · Dynamic pool 192.0.2.100 to 192.0.2.249"]
  ])("prints no null for %s", async (_, dhcp, expected) => {
    const { el } = await open(() => ({ dhcp: { enabled: true, ...dhcp }, leases: [lease()] }));
    const text = $(el, ".muted:not([role=status])")?.textContent ?? "";
    expect(text).toBe(expected);
    expect(el.shadowRoot!.textContent).not.toContain("null");
  });

  it("still lists the reservations when only the lan interface is not served", async () => {
    const { el } = await open(() => data([lease()], false));
    expect(cells(el)).toHaveLength(1);
    expect($(el, "[role=status]")!.textContent).toContain("off for its lan interface");
    expect(button(el, "Add reservation")).toBeDefined();
  });

  it.each([
    "02:00:00:00:00:05 already belongs to another static lease.",
    "192.0.2.99 is outside every DHCP pool of the router, so a reservation for it would be ignored."
  ])("shows the refusal of an add inline: %s", async (message) => {
    const { el } = await open((m) => {
      if (m.service === "set_static_lease") throw { code: "service_validation_error", message: "Validation error: " + message };
      return data([]);
    });
    click(button(el, "Add reservation"));
    await settle(el);
    type(field(el, "macs"), "02:00:00:00:00:05");
    type(field(el, "ip"), "192.0.2.99");
    submit($<HTMLFormElement>(el, "form")!);
    await settle(el);
    expect($(el, "form [role=alert]")!.textContent).toBe(message);
  });

  it("shows why a MAC in several reservations cannot be deleted", async () => {
    const message = "02:00:00:00:00:05 is in more than one static lease, so it is not clear which to delete. Remove the duplicate in LuCI.";
    const { el } = await open((m) => {
      if (m.service === "delete_static_lease") throw { code: "service_validation_error", message: "Validation error: " + message };
      return data([lease({ macs: ["02:00:00:00:00:05"] })]);
    });
    click($<HTMLButtonElement>(el, 'button[aria-label="Delete nas"]'));
    await settle(el);
    click($(el, "button.danger"));
    await settle(el);
    expect($$(el, "openwrt-dialog")[1].querySelector("[role=alert]")!.textContent).toBe(message);
  });
});

describe("DHCP reservations tab review fixes", () => {
  it.each(["001122334455", "0011.2233.4455", "00-11-22-33-44-55", "00:11:22:33:44:55", "0011.2233.44AB"])(
    "recognises the listed MAC when you type it as %s",
    async (typed) => {
      const listed = typed.toLowerCase().endsWith("ab") ? "00:11:22:33:44:ab" : "00:11:22:33:44:55";
      const { el, callWS } = await open(() => data([lease({ name: "tv", macs: [listed] })]));
      click(button(el, "Add reservation"));
      await settle(el);
      type(field(el, "macs"), typed);
      type(field(el, "ip"), "192.0.2.80");
      submit($<HTMLFormElement>(el, "form")!);
      await settle(el);
      expect($(el, "form [role=alert]")!.textContent).toContain("A reservation for tv already exists");
      expect(calls(callWS, "set_static_lease")).toHaveLength(0);
    }
  );

  it("sends a MAC that is not one of the listed ones normalised", async () => {
    const { el, callWS } = await open(() => data([TV]));
    click(button(el, "Add reservation"));
    await settle(el);
    type(field(el, "macs"), "0011.2233.4499");
    type(field(el, "ip"), "192.0.2.80");
    submit($<HTMLFormElement>(el, "form")!);
    await settle(el);
    expect(calls(callWS, "set_static_lease")[0].service_data.mac).toEqual(["00:11:22:33:44:99"]);
  });

  it("asks for a response when listing", async () => {
    const { callWS } = await open(() => data([]));
    expect(calls(callWS, "list_static_leases")[0].return_response).toBe(true);
  });

  it("puts the hint of a field outside its label and links it with aria-describedby", async () => {
    const { el } = await open(() => data([TV]));
    click($<HTMLButtonElement>(el, 'button[aria-label="Edit tv"]'));
    await settle(el);
    const input = field(el, "macs");
    const hint = $(el, "#" + input.getAttribute("aria-describedby"))!;
    expect(hint.textContent).toContain("identifies the reservation");
    expect(input.closest("label")!.contains(hint)).toBe(false);
    expect(field(el, "ip").hasAttribute("aria-describedby")).toBe(false);
  });

  it("starts an edit on the name, not on the read-only MAC", async () => {
    const { el } = await open(() => data([TV]));
    click($<HTMLButtonElement>(el, 'button[aria-label="Edit tv"]'));
    await settle(el);
    expect(field(el, "name").hasAttribute("autofocus")).toBe(true);
    expect(field(el, "macs").hasAttribute("autofocus")).toBe(false);
  });

  it("describes the delete question to assistive technology", async () => {
    const { el } = await open(() => data([TV]));
    click($<HTMLButtonElement>(el, 'button[aria-label="Delete tv"]'));
    await settle(el);
    const root = $$(el, "openwrt-dialog")[1].shadowRoot!;
    const dialog = root.querySelector("dialog")!;
    expect(root.querySelector("#" + dialog.getAttribute("aria-describedby"))!.textContent).toBe(
      "Delete the reservation of tv (192.0.2.60)?"
    );
  });

  it("moves the focus to Add after a delete, when the row that had it is gone", async () => {
    let leases = [TV];
    const { el } = await open((m) => {
      if (m.service === "delete_static_lease") leases = [];
      return data(leases);
    });
    click($<HTMLButtonElement>(el, 'button[aria-label="Delete tv"]'));
    await settle(el);
    click($(el, "button.danger"));
    await settle(el);
    expect(cells(el)).toHaveLength(0);
    expect(el.shadowRoot!.activeElement?.id).toBe("add");
  });
});
