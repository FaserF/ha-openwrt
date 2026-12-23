/**
 * Snapshot-cached WebSocket loader, range KPI helpers, and standalone auth-mode config
 * promoted from ha-finance-hub into @faserf/ha-ui v8.0.
 */

export type StandaloneAuthMode = "ingress_only" | "oidc" | "none";

export interface HaWsCacheEntry<T> {
  data: T;
  fetchedAt: number;
}

export interface HaWsCacheOptions {
  ttlMs?: number;
  storageKeyPrefix?: string;
}

export class HaWsSnapshotCache {
  private readonly ttlMs: number;
  private readonly prefix: string;
  private readonly mem = new Map<string, HaWsCacheEntry<unknown>>();

  constructor(options: HaWsCacheOptions = {}) {
    this.ttlMs = options.ttlMs ?? 30_000;
    this.prefix = options.storageKeyPrefix ?? "faserf-ws-cache:";
  }

  get<T>(key: string): T | null {
    const now = Date.now();
    const inMem = this.mem.get(key) as HaWsCacheEntry<T> | undefined;
    if (inMem && now - inMem.fetchedAt < this.ttlMs) {
      return inMem.data;
    }
    try {
      const raw = globalThis.sessionStorage?.getItem(this.prefix + key);
      if (!raw) return null;
      const parsed = JSON.parse(raw) as HaWsCacheEntry<T>;
      if (parsed && typeof parsed.fetchedAt === "number" && now - parsed.fetchedAt < this.ttlMs) {
        this.mem.set(key, parsed);
        return parsed.data;
      }
    } catch {
      // sessionStorage unavailable or malformed entry
    }
    return null;
  }

  set<T>(key: string, data: T): void {
    const entry: HaWsCacheEntry<T> = { data, fetchedAt: Date.now() };
    this.mem.set(key, entry);
    try {
      globalThis.sessionStorage?.setItem(this.prefix + key, JSON.stringify(entry));
    } catch {
      // Ignore quota / private-mode storage errors
    }
  }

  invalidate(key?: string): void {
    if (key) {
      this.mem.delete(key);
      try {
        globalThis.sessionStorage?.removeItem(this.prefix + key);
      } catch {
        // Ignore storage errors
      }
      return;
    }
    this.mem.clear();
  }
}

export type KpiRangeKey = "1d" | "7d" | "30d" | "90d" | "1y" | "ytd" | "all";

export interface TimedValue {
  ts: number;
  value: number;
}

export function filterSeriesByRange(points: readonly TimedValue[], range: KpiRangeKey, nowMs = Date.now()): TimedValue[] {
  if (range === "all" || points.length === 0) return [...points];
  let cutoff = 0;
  if (range === "ytd") {
    const d = new Date(nowMs);
    cutoff = Date.UTC(d.getUTCFullYear(), 0, 1);
  } else {
    const dayMs = 86_400_000;
    const days: Record<Exclude<KpiRangeKey, "all" | "ytd">, number> = {
      "1d": 1,
      "7d": 7,
      "30d": 30,
      "90d": 90,
      "1y": 365,
    };
    cutoff = nowMs - days[range] * dayMs;
  }
  return points.filter((p) => p.ts >= cutoff);
}

export function computeRangeDelta(points: readonly TimedValue[], range: KpiRangeKey, nowMs = Date.now()): {
  absolute: number;
  percent: number | null;
} {
  const slice = filterSeriesByRange(points, range, nowMs);
  if (slice.length < 2) return { absolute: 0, percent: null };
  const first = slice[0].value;
  const last = slice[slice.length - 1].value;
  const absolute = last - first;
  const percent = first === 0 ? null : (absolute / Math.abs(first)) * 100;
  return { absolute, percent };
}
