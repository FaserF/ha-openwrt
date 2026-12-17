import { beforeEach, describe, expect, it, vi } from "vitest";
import type { StaticLeases } from "../../shared/types";
import "./index";
import type { OpenWrtDhcpTab } from "./dhcp-tab";
import { $, $$, click, defer, hassOf, mount, settle, submit, type } from "./test-helpers";

// The behaviour shared by the DHCP and DNS tabs lives in ActionTab; the DHCP tab is the vehicle here.

const list = (...names: string[]): { response: StaticLeases } => ({
  response: {
    dhcp: { enabled: true, subnet: null, pool_start: null, pool_end: null },
    leases: names.map((name, i) => ({ macs: ["02:00:00:00:00:0" + i], ip: "192.0.2." + (i + 10), name, dns: false, leasetime: null, editable: true, active: null }))
  }
});
const names = (el: OpenWrtDhcpTab) => $$(el, "tbody tr td:first-child").map((td) => td.textContent!.trim());
const button = (el: OpenWrtDhcpTab, text: string) => $$<HTMLButtonElement>(el, "button").find((b) => b.textContent!.trim() === text)!;
const alerts = (el: OpenWrtDhcpTab) => $$(el, "[role=alert]").map((a) => a.textContent);
const nativeDialog = (el: OpenWrtDhcpTab, i = 0) => $$(el, "openwrt-dialog")[i].shadowRoot!.querySelector<HTMLDialogElement>("dialog")!;

/** callWS that holds every list call until the test settles it, one queue per router. */
function slowRouters() {
  const pending: Record<string, ReturnType<typeof defer>[]> = { e1: [], e2: [] };
  const callWS = vi.fn((msg: Record<string, any>) => {
    const d = defer();
    pending[msg.service_data.config_entry_id].push(d);
    return d.promise;
  });
  return { pending, callWS };
}

beforeEach(() => { document.body.innerHTML = ""; });

describe("loading", () => {
  it("shows a loading state until the router answers", async () => {
    const { pending, callWS } = slowRouters();
    const el = await mount<OpenWrtDhcpTab>("openwrt-dhcp-tab", { hass: hassOf(callWS), entryId: "e1" });
    expect($(el, "[role=status]")!.textContent).toBe("Loading…");
    pending.e1[0].resolve(list("nas"));
    await settle(el);
    expect($(el, "[role=status]")).toBeNull();
  });

  it("keeps Refresh available when the first load fails", async () => {
    const callWS = vi.fn().mockRejectedValueOnce({ message: "Router unreachable" }).mockResolvedValue(list("nas"));
    const el = await mount<OpenWrtDhcpTab>("openwrt-dhcp-tab", { hass: hassOf(callWS), entryId: "e1" });
    expect(alerts(el)).toEqual(["Router unreachable"]);
    expect(button(el, "Add reservation").disabled).toBe(true);
    click(button(el, "Refresh"));
    await settle(el);
    expect(names(el)).toEqual(["nas"]);
    expect(alerts(el)).toEqual([]);
  });

  it("lets the newest list win when answers arrive out of order", async () => {
    const { pending, callWS } = slowRouters();
    const el = await mount<OpenWrtDhcpTab>("openwrt-dhcp-tab", { hass: hassOf(callWS), entryId: "e1" });
    click(button(el, "Refresh"));
    await settle(el);
    pending.e1[1].resolve(list("new"));
    await settle(el);
    pending.e1[0].resolve(list("old"));
    await settle(el);
    expect(names(el)).toEqual(["new"]);
  });
});

describe("changing router", () => {
  it("ignores a slow list of the previous router", async () => {
    const { pending, callWS } = slowRouters();
    const el = await mount<OpenWrtDhcpTab>("openwrt-dhcp-tab", { hass: hassOf(callWS), entryId: "e1" });
    el.entryId = "e2";
    await settle(el);
    pending.e2[0].resolve(list("on-e2"));
    await settle(el);
    pending.e1[0].resolve(list("on-e1"));
    await settle(el);
    expect(names(el)).toEqual(["on-e2"]);
  });

  it("ignores a late failure of the previous router", async () => {
    const { pending, callWS } = slowRouters();
    const el = await mount<OpenWrtDhcpTab>("openwrt-dhcp-tab", { hass: hassOf(callWS), entryId: "e1" });
    el.entryId = "e2";
    await settle(el);
    pending.e2[0].resolve(list("on-e2"));
    await settle(el);
    pending.e1[0].reject({ message: "Router 1 unreachable" });
    await settle(el);
    expect(alerts(el)).toEqual([]);
    expect(names(el)).toEqual(["on-e2"]);
  });

  it("drops the previous router error while the new one loads", async () => {
    const { pending, callWS } = slowRouters();
    const el = await mount<OpenWrtDhcpTab>("openwrt-dhcp-tab", { hass: hassOf(callWS), entryId: "e1" });
    pending.e1[0].reject({ message: "Router 1 unreachable" });
    await settle(el);
    expect(alerts(el)).toEqual(["Router 1 unreachable"]);
    el.entryId = "e2";
    await settle(el);
    expect(alerts(el)).toEqual([]);
    expect($(el, "[role=status]")).not.toBeNull();
  });

  it("drops the previous router list while the new one loads", async () => {
    const { pending, callWS } = slowRouters();
    const el = await mount<OpenWrtDhcpTab>("openwrt-dhcp-tab", { hass: hassOf(callWS), entryId: "e1" });
    pending.e1[0].resolve(list("on-e1"));
    await settle(el);
    el.entryId = "e2";
    await settle(el);
    expect($(el, "table")).toBeNull();
  });
});

describe("hass", () => {
  it("is not reactive, but the latest one makes the calls", async () => {
    const first = vi.fn().mockResolvedValue(list());
    const second = vi.fn().mockResolvedValue(list());
    const el = await mount<OpenWrtDhcpTab>("openwrt-dhcp-tab", { hass: hassOf(first), entryId: "e1" });
    el.hass = hassOf(second);
    expect(el.isUpdatePending).toBe(false);
    click(button(el, "Refresh"));
    await settle(el);
    expect(first).toHaveBeenCalledTimes(1);
    expect(second).toHaveBeenCalledTimes(1);
  });
});

describe("a write in flight", () => {
  async function addInFlight() {
    const set = defer();
    const callWS = vi.fn((msg: Record<string, any>) => (msg.service === "set_static_lease" ? set.promise : Promise.resolve(list())));
    const el = await mount<OpenWrtDhcpTab>("openwrt-dhcp-tab", { hass: hassOf(callWS), entryId: "e1" });
    click(button(el, "Add reservation"));
    await settle(el);
    type($<HTMLInputElement>(el, "input[name=macs]")!, "02:00:00:00:00:01");
    type($<HTMLInputElement>(el, "input[name=ip]")!, "192.0.2.20");
    submit($<HTMLFormElement>(el, "form")!);
    await settle(el);
    return { el, set };
  }

  it("keeps the dialog open on Escape so the error is always shown", async () => {
    const { el, set } = await addInFlight();
    const cancel = new Event("cancel", { cancelable: true });
    nativeDialog(el).dispatchEvent(cancel);
    expect(cancel.defaultPrevented).toBe(true);
    nativeDialog(el).close(); // a browser may still close it, e.g. on a second Escape
    await settle(el);
    expect(nativeDialog(el).open).toBe(true);
    expect(button(el, "Cancel").disabled).toBe(true);
    set.reject({ message: "IP already used" });
    await settle(el);
    expect(alerts(el)).toEqual(["IP already used"]);
    expect(nativeDialog(el).open).toBe(true);
    expect(button(el, "Cancel").disabled).toBe(false);
  });

  it("closes on Escape once the write is done", async () => {
    const { el, set } = await addInFlight();
    set.reject({ message: "IP already used" });
    await settle(el);
    const cancel = new Event("cancel", { cancelable: true });
    nativeDialog(el).dispatchEvent(cancel);
    expect(cancel.defaultPrevented).toBe(false);
    nativeDialog(el).close();
    await settle(el);
    expect($(el, "form")).toBeNull();
    expect(nativeDialog(el).open).toBe(false);
  });
});

describe("a failed write", () => {
  const reloadFailed = { code: "home_assistant_error", message: "The change was saved, but the DHCP server did not reload: timeout" };

  async function addThatFails(error: unknown) {
    let saved = false;
    const callWS = vi.fn(async (msg: Record<string, any>) => {
      if (msg.service === "set_static_lease") {
        saved = true;
        throw error;
      }
      return saved ? list("saved") : list();
    });
    const el = await mount<OpenWrtDhcpTab>("openwrt-dhcp-tab", { hass: hassOf(callWS), entryId: "e1" });
    click(button(el, "Add reservation"));
    await settle(el);
    type($<HTMLInputElement>(el, "input[name=macs]")!, "02:00:00:00:00:01");
    type($<HTMLInputElement>(el, "input[name=ip]")!, "192.0.2.20");
    submit($<HTMLFormElement>(el, "form")!);
    await settle(el);
    return { el, callWS };
  }

  it("lists again, because the change may have been saved, and keeps the error in the dialog", async () => {
    const { el, callWS } = await addThatFails(reloadFailed);
    expect(callWS.mock.calls.filter(([m]) => m.service === "list_static_leases")).toHaveLength(2);
    expect(names(el)).toEqual(["saved"]);
    expect(alerts(el)).toEqual([reloadFailed.message]);
    expect(nativeDialog(el).open).toBe(true);
  });

  it("says the connection was lost when that is what rejected, and lists again", async () => {
    const { el, callWS } = await addThatFails(3);
    expect(callWS.mock.calls.filter(([m]) => m.service === "list_static_leases")).toHaveLength(2);
    expect($(el, "form [role=alert]")!.textContent).toBe("Connection to Home Assistant lost (code 3)");
  });
});
