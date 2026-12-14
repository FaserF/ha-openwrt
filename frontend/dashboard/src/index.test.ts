import { describe, expect, it } from "vitest";
import "./index";

describe("openwrt dashboard bundle", () => {
  it("registers custom elements and strategy", () => {
    expect(customElements.get("openwrt-router-card")).toBeDefined();
    expect(customElements.get("openwrt-device-actions")).toBeDefined();
    expect(customElements.get("ll-strategy-section-openwrt-network-strategy")).toBeDefined();
  });
});
