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

/**
 * A message for whatever a call rejected with. WebSocket errors are plain `{code, message}`
 * objects, and a lost connection rejects with a bare number (home-assistant-js-websocket's
 * ERR_CONNECTION_LOST is 3).
 */
export function errMsg(err: unknown): string {
  const message = (err as { message?: unknown } | null)?.message;
  if (typeof message === "string" && message) return message;
  if (typeof err === "number") return `Connection to Home Assistant lost (code ${err})`;
  if (typeof err === "string" && err) return err;
  return "Unexpected error while talking to Home Assistant";
}
