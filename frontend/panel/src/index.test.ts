import type { LitElement } from "lit";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { HassLike, XraySnapshot } from "../../shared/types";
import "./index";
import type { OpenWrtXrayPanel } from "./index";
import { $, $$, calls, click, mount, settle } from "./test-helpers";

const router = (entry_id: string, host: string) => ({ entry_id, host, model: "AP", firmware: "25.12", uptime: 1, cpu_load: 1, mem_pct: 2, online: true, client_count: 1 });
const SNAP: XraySnapshot = {
  routers: [router("e1", "192.168.1.1"), router("e2", "192.168.1.2")],
  clients: [{ mac: "aa:bb:cc:dd:ee:ff", ip: "192.0.2.50", hostname: "nas", ssid: "", signal: null, router_host: "192.168.1.1" }]
};

async function panel() {
  const callWS = vi.fn(async (msg: Record<string, any>) => {
    if (msg.type === "openwrt/xray_snapshot") return SNAP;
    const empty = msg.service === "list_dns_records" ? { records: [] } : { dhcp: { enabled: true, subnet: null, pool_start: null, pool_end: null }, leases: [] };
    return { response: empty };
  });
  const el = await mount<OpenWrtXrayPanel>("openwrt-xray-panel", { hass: { callWS } as unknown as HassLike });
  return { el, callWS };
}
const tab = (el: OpenWrtXrayPanel, id: string) => $<HTMLButtonElement>(el, "#tab-" + id)!;
const select = async (el: OpenWrtXrayPanel, value: string) => {
  const s = $<HTMLSelectElement>(el, "header select")!;
  s.value = value;
  s.dispatchEvent(new Event("change"));
  await settle(el);
};

beforeEach(() => { document.body.innerHTML = ""; });

describe("X-Ray panel shell", () => {
  it("keeps the overview of routers and clients", async () => {
    const { el } = await panel();
    const overview = $(el, "openwrt-overview-tab")!.shadowRoot!;
    expect(overview.textContent).toContain("192.168.1.2");
    expect(overview.querySelector("tbody")!.textContent).toContain("aa:bb:cc:dd:ee:ff");
  });

  it("remembers the selected router across tabs", async () => {
    const { el, callWS } = await panel();
    expect($(el, "header select")).toBeNull();
    click(tab(el, "dhcp"));
    await settle(el);
    expect(calls(callWS, "list_static_leases").map((m) => m.service_data.config_entry_id)).toEqual(["e1"]);
    await select(el, "e2");
    click(tab(el, "dns"));
    await settle(el);
    expect(calls(callWS, "list_static_leases").slice(-1)[0].service_data.config_entry_id).toBe("e2");
    expect(calls(callWS, "list_dns_records").map((m) => m.service_data.config_entry_id)).toEqual(["e2"]);
  });

  it("moves between tabs with the arrow keys", async () => {
    const { el } = await panel();
    $(el, "[role=tablist]")!.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }));
    await settle(el);
    expect(tab(el, "dhcp").getAttribute("aria-selected")).toBe("true");
    expect($$(el, "[role=tab]").filter((t) => t.getAttribute("tabindex") === "0")).toHaveLength(1);
  });
});

describe("X-Ray panel keyboard and refresh", () => {
  const press = async (el: OpenWrtXrayPanel, key: string) => {
    $(el, "[role=tablist]")!.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
    await settle(el);
  };
  const selected = (el: OpenWrtXrayPanel) => $$(el, "[role=tab]").find((t) => t.getAttribute("aria-selected") === "true")!.id;

  it.each([
    ["overview", "ArrowRight", "tab-dhcp"],
    ["overview", "ArrowLeft", "tab-dns"],
    ["dns", "ArrowRight", "tab-overview"],
    ["dns", "Home", "tab-overview"],
    ["overview", "End", "tab-dns"]
  ])("from the %s tab, %s selects %s and focuses it", async (from, key, to) => {
    const { el } = await panel();
    click(tab(el, from));
    await settle(el);
    await press(el, key);
    expect(selected(el)).toBe(to);
    expect(el.shadowRoot!.activeElement?.id).toBe(to);
  });

  it("ignores other keys", async () => {
    const { el } = await panel();
    await press(el, "a");
    expect(selected(el)).toBe("tab-overview");
  });
});

describe("X-Ray panel refresh", () => {
  it("keeps the selected router when the overview is refreshed", async () => {
    const { el, callWS } = await panel();
    click(tab(el, "dhcp"));
    await settle(el);
    await select(el, "e2");
    click(tab(el, "overview"));
    await settle(el);
    const overview = $<LitElement>(el, "openwrt-overview-tab")!;
    click($$(overview, "button").find((b) => b.textContent === "Refresh"));
    await settle(el);
    expect(callWS.mock.calls.filter(([m]) => m.type === "openwrt/xray_snapshot")).toHaveLength(2);
    click(tab(el, "dhcp"));
    await settle(el);
    expect($<HTMLSelectElement>(el, "header select")!.value).toBe("e2");
    expect(calls(callWS, "list_static_leases").slice(-1)[0].service_data.config_entry_id).toBe("e2");
  });
});
