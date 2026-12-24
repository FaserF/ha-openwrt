/**
 * Standalone PWA <-> Home Assistant HTTP JSON-RPC bridge.
 * Lets any Lit `<*-panel>` using `hass.callWS(...)` run identically outside Home Assistant
 * behind Ingress, HA OIDC Server SSO (`oauth2-proxy`), or optional no-auth mode.
 */

export interface StandaloneSessionInfo {
  ok: boolean;
  auth_mode: "ingress_only" | "oidc" | "none" | string;
  domain: string;
  version?: string;
  user?: {
    id?: string;
    name?: string;
    is_admin?: boolean;
  };
  locale?: {
    language?: string;
  };
}

export interface StandaloneHassConfig {
  rpcUrl: string;
  sessionUrl?: string;
  /** Redirect target on HTTP 401; pass `null` to disable auto-redirect. */
  authRedirectUrl?: string | null;
  onAuthError?: (status: number, message: string) => void;
}

export interface StandaloneHassLike {
  callWS<T = unknown>(msg: Record<string, unknown>): Promise<T>;
  user?: { id?: string; name?: string; is_admin?: boolean };
  locale?: { language?: string };
  states: Record<string, { state: string; attributes: Record<string, unknown> }>;
  authMode?: string;
  loadSession(): Promise<StandaloneSessionInfo | null>;
}

/** Create a drop-in `HassLike` object backed by a Home Assistant `standalone_pwa` JSON-RPC endpoint. */
export function createStandaloneHass(config: StandaloneHassConfig): StandaloneHassLike {
  const redirectOnAuth = config.authRedirectUrl === undefined ? "/oauth2/start" : config.authRedirectUrl;

  const handleUnauthorized = (status: number, message: string): void => {
    if (config.onAuthError) {
      config.onAuthError(status, message);
      return;
    }
    if (redirectOnAuth && typeof window !== "undefined") {
      const rd = encodeURIComponent(window.location.href);
      window.location.assign(`${redirectOnAuth}?rd=${rd}`);
    }
  };

  const hass: StandaloneHassLike = {
    states: {},
    locale: { language: typeof navigator !== "undefined" ? navigator.language.slice(0, 2) : "en" },
    async loadSession(): Promise<StandaloneSessionInfo | null> {
      if (!config.sessionUrl) return null;
      const resp = await fetch(config.sessionUrl, {
        method: "GET",
        credentials: "include",
        headers: { Accept: "application/json" },
      });
      if (resp.status === 401 || resp.status === 403) {
        handleUnauthorized(resp.status, `Session check failed (${resp.status})`);
        return null;
      }
      if (!resp.ok) return null;
      const data = (await resp.json()) as StandaloneSessionInfo;
      if (data.user) hass.user = data.user;
      if (data.locale?.language) hass.locale = data.locale;
      hass.authMode = data.auth_mode;
      return data;
    },
    async callWS<T = unknown>(msg: Record<string, unknown>): Promise<T> {
      const resp = await fetch(config.rpcUrl, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify(msg),
      });
      if (resp.status === 401) {
        handleUnauthorized(401, "Authentication required");
        throw new Error("Authentication required (401)");
      }
      const payload = (await resp.json().catch(() => ({}))) as {
        ok?: boolean;
        result?: T;
        error?: { code?: string; message?: string };
      };
      if (!resp.ok || payload.ok === false) {
        const message = payload.error?.message || `RPC request failed (${resp.status})`;
        const err = new Error(message) as Error & { code?: string; status?: number };
        err.code = payload.error?.code;
        err.status = resp.status;
        throw err;
      }
      return (payload.result as T);
    },
  };

  return hass;
}
