import type { HassLike } from "../../shared/types";

/**
 * Call an openwrt action over the WebSocket and return its response.
 * Actions without a response (delete_*) must pass `response = false`: Home Assistant
 * rejects `return_response` for them.
 */
export async function callAction<T = unknown>(
  hass: HassLike,
  service: string,
  entryId: string,
  data: Record<string, unknown> = {},
  response = true
): Promise<T> {
  const res = await hass.callWS<{ response?: T }>({
    type: "call_service",
    domain: "openwrt",
    service,
    service_data: { config_entry_id: entryId, ...data },
    ...(response ? { return_response: true } : {})
  });
  return res.response as T;
}

/** WebSocket errors are plain `{code, message}` objects, not Error instances. */
export const errMsg = (err: unknown): string => (err as { message?: string } | null)?.message ?? String(err);
