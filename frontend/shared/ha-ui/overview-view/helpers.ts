import type {
  AutoOverviewCallbacks,
  AutoOverviewState,
  HaDeviceRegistryEntry,
  HaEntityRegistryEntry,
  HaStatusTone,
  OverviewHassApi,
} from "./types";

export async function loadIntegrationOverviewData(
  hass: OverviewHassApi,
  domain: string,
): Promise<Pick<AutoOverviewState, "entities" | "devices" | "loading" | "error">> {
  if (!hass.callWS) {
    const fallback: HaEntityRegistryEntry[] = Object.keys(hass.states ?? {})
      .filter((eid) => eid.includes(domain))
      .map((eid) => ({ entity_id: eid, platform: domain }));
    return { entities: fallback, devices: {}, loading: false };
  }
  const [entityReg, deviceReg] = await Promise.all([
    hass.callWS<HaEntityRegistryEntry[]>({ type: "config/entity_registry/list" }),
    hass.callWS<HaDeviceRegistryEntry[]>({ type: "config/device_registry/list" }),
  ]);
  const devices: Record<string, HaDeviceRegistryEntry> = {};
  const domainDeviceIds = new Set<string>();
  for (const dev of deviceReg ?? []) {
    devices[dev.id] = dev;
    if (dev.identifiers?.some(([dom]) => dom === domain)) {
      domainDeviceIds.add(dev.id);
    }
  }
  const entities = (entityReg ?? []).filter(
    (e) =>
      !e.disabled_by &&
      (e.platform === domain || (e.device_id ? domainDeviceIds.has(e.device_id) : false)),
  );
  return { entities, devices, loading: false, error: "" };
}

export function stateTone(stateVal: string, platform: string): HaStatusTone {
  const s = stateVal.toLowerCase();
  if (s === "unavailable" || s === "unknown" || s === "error" || s === "problem") return "neg";
  if (s === "on" || s === "connected" || s === "ok" || s === "home" || s === "active") return "pos";
  if (s === "off" || s === "idle" || s === "standby" || s === "not_home") return "neutral";
  if (platform === "update" && s === "on") return "warn";
  return "accent";
}

export function formatAttrValue(val: unknown): string {
  if (val === null || val === undefined) return "—";
  if (typeof val === "object") {
    try {
      return JSON.stringify(val, null, 2);
    } catch {
      return String(val);
    }
  }
  return String(val);
}

export async function triggerEntityAction(
  hass: OverviewHassApi,
  entityId: string,
  service: string,
  data: Record<string, unknown>,
  cb: AutoOverviewCallbacks,
): Promise<void> {
  if (!hass.callService) return;
  const [entDomain] = entityId.split(".");
  cb.onStateChange({ busyEntityId: entityId });
  try {
    await hass.callService(entDomain, service, { entity_id: entityId, ...data });
    cb.onNotify?.(`Updated ${entityId}`);
  } catch (err) {
    cb.onNotify?.(err instanceof Error ? err.message : String(err), true);
  } finally {
    cb.onStateChange({ busyEntityId: undefined });
  }
}

export function openHaMoreInfo(host: EventTarget | null, entityId: string): void {
  if (!host) return;
  host.dispatchEvent(
    new CustomEvent("hass-more-info", {
      detail: { entityId },
      bubbles: true,
      composed: true,
    }),
  );
}

export async function copyEntityId(entityId: string, cb: AutoOverviewCallbacks): Promise<void> {
  try {
    await navigator.clipboard?.writeText(entityId);
    cb.onNotify?.(`Copied ${entityId}`);
  } catch {
    cb.onNotify?.(entityId);
  }
}
