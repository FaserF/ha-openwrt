import { describe, expect, it, vi } from "vitest";
import type { HassLike } from "../../shared/types";
import { callAction, errMsg } from "./actions";

describe("action client", () => {
  it("sends call_service with the config entry and returns the unwrapped response", async () => {
    const callWS = vi.fn().mockResolvedValue({ context: {}, response: { leases: [] } });
    const out = await callAction(({ callWS }) as unknown as HassLike, "list_static_leases", "e1", { x: 1 });
    expect(callWS).toHaveBeenCalledWith({
      type: "call_service", domain: "openwrt", service: "list_static_leases",
      service_data: { config_entry_id: "e1", x: 1 }, return_response: true
    });
    expect(out).toEqual({ leases: [] });
  });

  it("leaves return_response out for actions without a response", async () => {
    const callWS = vi.fn().mockResolvedValue({ context: {} });
    await callAction(({ callWS }) as unknown as HassLike, "delete_static_lease", "e1", { id: "cfg1" }, false);
    expect(callWS.mock.calls[0][0]).not.toHaveProperty("return_response");
  });

  it("reads the message of WebSocket error objects", () => {
    expect(errMsg({ code: "home_assistant_error", message: "Router unreachable" })).toBe("Router unreachable");
    expect(errMsg(new Error("boom"))).toBe("boom");
  });
});

describe("error messages", () => {
  it("drops the Validation error prefix Home Assistant puts before a refused input", () => {
    expect(errMsg({ code: "service_validation_error", message: "Validation error: bad ip" })).toBe("bad ip");
    expect(errMsg({ code: "home_assistant_error", message: "Validation error: bad ip" })).toBe("Validation error: bad ip");
  });

  it("explains a lost connection, which rejects with a bare number", () => {
    expect(errMsg(3)).toBe("Connection to Home Assistant lost (code 3)");
  });

  it("falls back to something readable for other rejections", () => {
    expect(errMsg({ code: "unknown" })).toBe("Unexpected error while talking to Home Assistant");
    expect(errMsg(undefined)).toBe("Unexpected error while talking to Home Assistant");
    expect(errMsg("boom")).toBe("boom");
  });
});
