import { describe, expect, it } from "vitest";
import { resolveInitialPanelRoute } from "@faserf/ha-ui";
import { getStrings, resolvePanelLang } from "./i18n";

describe("ha-openwrt", () => {
  it("resolves initial panel route", () => {
    expect(resolveInitialPanelRoute({ startTab: "overview" }, "")).toEqual({
      tab: "overview",
      sysTab: "config",
    });
  });

  it("resolves DE/EN panel language from hass locale", () => {
    expect(resolvePanelLang({ locale: { language: "de-DE" } })).toBe("de");
    expect(resolvePanelLang({ locale: { language: "en-US" } })).toBe("en");
    expect(resolvePanelLang(undefined)).toBe("en");
    expect(getStrings("de").clients).toBe("Geräte");
    expect(getStrings("en").clients).toBe("Clients");
  });
});
