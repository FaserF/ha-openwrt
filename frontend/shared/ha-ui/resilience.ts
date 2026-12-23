/**
 * Lightweight HA-Panel Resilience Controller (strictly NO Service Worker registration).
 * Home Assistant owns the root Service Worker scope; this module safely provides
 * reconnect supervision, offline mutation queueing, adaptive low-perf throttling,
 * and horizontal table scroll indicators inside Shadow DOM panels.
 */
import { css, html, nothing, type TemplateResult } from "lit";
import {
  FaserfPerformanceEngine,
  NetworkSupervisor,
  OfflineMutationQueue,
  type ConnectivityState,
  type NetworkSupervisorSnapshot,
} from "@faserf/pwa-core";

export interface HaResilienceState {
  status: ConnectivityState;
  queuedCount: number;
  secondsToRetry: number;
  isRetrying: boolean;
  lowPerf: boolean;
}

export class HaPanelResilienceController {
  readonly queue: OfflineMutationQueue;
  readonly supervisor: NetworkSupervisor;
  readonly perfEngine: FaserfPerformanceEngine;
  private unsubscribe?: () => void;

  constructor(domain: string, onUpdate?: (state: HaResilienceState) => void) {
    this.queue = new OfflineMutationQueue({ appId: `ha-${domain}` });
    this.perfEngine = new FaserfPerformanceEngine({ storageKey: `faserf_ha_perf:${domain}` });
    this.supervisor = new NetworkSupervisor({
      onStatusChange: (snap) => onUpdate?.(this.buildState(snap)),
    });
  }

  private buildState(snap: NetworkSupervisorSnapshot): HaResilienceState {
    return {
      status: snap.status,
      queuedCount: this.queue.count(),
      secondsToRetry: snap.secondsToRetry,
      isRetrying: snap.isRetrying,
      lowPerf: this.perfEngine.isActive(),
    };
  }

  getState(): HaResilienceState {
    return this.buildState(this.supervisor.getSnapshot());
  }

  start(onUpdate?: (state: HaResilienceState) => void): void {
    this.perfEngine.start();
    if (onUpdate) {
      this.unsubscribe = this.supervisor.subscribe((snap) => onUpdate(this.buildState(snap)));
    }
    this.supervisor.start();
  }

  stop(): void {
    this.unsubscribe?.();
    this.unsubscribe = undefined;
    this.supervisor.stop();
    this.perfEngine.stop();
  }
}

export const haResilienceStyles = css`
  .ha-offline-banner {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 10px;
    padding: 8px 14px;
    margin-bottom: 12px;
    border-radius: 12px;
    font-size: 0.8rem;
    font-weight: 600;
    color: #fef3c7;
    background: rgba(245, 158, 11, 0.16);
    border: 1px solid rgba(245, 158, 11, 0.35);
  }

  .ha-offline-banner.offline {
    color: #ffe4e6;
    background: rgba(244, 63, 94, 0.16);
    border-color: rgba(244, 63, 94, 0.38);
  }

  .ha-offline-badge {
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 0.72rem;
    background: rgba(255, 255, 255, 0.12);
    font-family: var(--faserf-font-mono, monospace);
  }
`;

export function renderOfflineBanner(
  state: HaResilienceState,
  onRetry?: () => void
): TemplateResult | typeof nothing {
  if (state.status === "online" && state.queuedCount === 0) return nothing;
  const offline = state.status === "offline";
  const text = offline
    ? `Home Assistant unreachable — retrying in ${state.secondsToRetry}s`
    : state.status === "connecting"
      ? "Reconnecting to Home Assistant…"
      : "Syncing queued actions…";

  return html`
    <div class="ha-offline-banner ${offline ? "offline" : ""}" role="status" aria-live="polite">
      <span>${text}</span>
      ${state.queuedCount > 0 ? html`<span class="ha-offline-badge">${state.queuedCount} queued</span>` : nothing}
      ${onRetry
        ? html`<button class="ha-ui-btn" ?disabled=${state.isRetrying} @click=${onRetry}>Retry</button>`
        : nothing}
    </div>
  `;
}

/** Attach horizontal scroll arrow buttons inside a Shadow DOM root. */
export function attachTableScrollIndicators(root: ShadowRoot | HTMLElement): () => void {
  const scrollables = Array.from(root.querySelectorAll<HTMLElement>(".ha-scroll-x, .overflow-x-auto"));
  const handlers: Array<() => void> = [];

  for (const el of scrollables) {
    if (el.dataset.faserfScrollBound) continue;
    el.dataset.faserfScrollBound = "1";
    const onScroll = () => {
      const hasRight = el.scrollLeft + el.clientWidth < el.scrollWidth - 8;
      const hasLeft = el.scrollLeft > 8;
      el.dataset.scrollLeft = hasLeft ? "1" : "0";
      el.dataset.scrollRight = hasRight ? "1" : "0";
    };
    el.addEventListener("scroll", onScroll, { passive: true });
    onScroll();
    handlers.push(() => el.removeEventListener("scroll", onScroll));
  }

  return () => handlers.forEach((fn) => fn());
}
