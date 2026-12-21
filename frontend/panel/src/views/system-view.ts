import { html, nothing, type TemplateResult } from "lit";
import {
  renderEmptyState,
  renderLogViewer,
  renderStatusPill,
  type HaLogEntry,
  type LogLevel,
} from "@faserf/ha-ui";
import type { PanelStrings } from "../i18n";
import type { RouterNode, ServiceNode } from "../types";

export interface SystemViewState {
  logs: HaLogEntry[];
  logsLoading: boolean;
  logsError: string;
  logsFilter: string;
  logsLevel: LogLevel | "all";
  busyService: string;
  confirm?: {
    title: string;
    body: string;
    danger?: boolean;
    onConfirm: () => void;
  };
}

export interface SystemViewCallbacks {
  onLoadLogs: () => void;
  onLogsFilter: (q: string) => void;
  onLogsLevel: (level: LogLevel | "all") => void;
  onServiceAction: (name: string, action: "start" | "stop" | "restart") => void;
  onReboot: () => void;
  onRequestConfirm: (confirm: SystemViewState["confirm"]) => void;
}

export function renderOpenWrtSystem(
  router: RouterNode | undefined,
  services: ReadonlyArray<ServiceNode>,
  state: SystemViewState,
  t: PanelStrings,
  cb: SystemViewCallbacks,
): TemplateResult {
  const host = router?.name || router?.host || t.router;
  const routerServices = router ? services.filter((s) => s.entry_id === router.entry_id) : services;
  const canWriteServices = router?.capabilities?.write_services ?? true;
  const canReboot = router?.capabilities?.write_system ?? true;

  return html`
    <div class="ha-tab-enter" style="display:flex;flex-direction:column;gap:14px">
      <!-- Reboot Card -->
      <div
        style="padding:14px;border-radius:var(--faserf-radius-lg,16px);background:var(--faserf-surface,var(--surface));border:1px solid var(--faserf-border,var(--border));box-shadow:var(--faserf-shadow-1);display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap"
      >
        <div>
          <div style="font-weight:700;font-size:0.98rem">${t.rebootRouter}</div>
          <div style="font-size:0.8rem;color:var(--faserf-text-muted,var(--muted));margin-top:2px">
            ${t.rebootDesc}
          </div>
          ${!canReboot
            ? html`<div style="font-size:0.74rem;color:var(--faserf-warn,#d97706);margin-top:4px">${t.permMissing}: write_system</div>`
            : nothing}
        </div>
        <button
          class="ha-ui-btn"
          style="background:var(--faserf-err,#dc2626);color:#fff;border-color:transparent;min-height:44px"
          ?disabled=${!router || !canReboot}
          @click=${() =>
            cb.onRequestConfirm({
              title: t.rebootConfirmTitle,
              body: t.rebootConfirmBody.replace("{host}", host),
              danger: true,
              onConfirm: cb.onReboot,
            })}
        >
          ${t.rebootRouter}
        </button>
      </div>

      <!-- Services Card -->
      <div
        style="padding:14px;border-radius:var(--faserf-radius-lg,16px);background:var(--faserf-surface,var(--surface));border:1px solid var(--faserf-border,var(--border));box-shadow:var(--faserf-shadow-1)"
      >
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px">
          <strong style="font-size:0.98rem">${t.services} (${routerServices.length})</strong>
          ${!canWriteServices
            ? html`<span style="font-size:0.74rem;color:var(--faserf-warn,#d97706)">${t.permMissing}</span>`
            : nothing}
        </div>
        ${routerServices.length === 0
          ? renderEmptyState({ title: t.services, subtitle: t.noDataHint })
          : html`
              <div style="display:flex;flex-direction:column;gap:6px">
                ${routerServices.map((svc) => {
                  const isBusy = state.busyService === svc.name;
                  return html`
                    <div
                      style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;padding:8px 10px;border-radius:10px;background:var(--faserf-surface-2,var(--surface-2));border:1px solid var(--faserf-border,var(--border))"
                    >
                      <div style="display:flex;align-items:center;gap:8px">
                        <strong style="font-size:0.88rem">${svc.name}</strong>
                        ${renderStatusPill(svc.running ? t.running : t.stopped, svc.running ? "pos" : "neg")}
                      </div>
                      <div style="display:flex;gap:6px">
                        ${!svc.running
                          ? html`<button
                              class="ha-ui-btn"
                              ?disabled=${isBusy || !canWriteServices}
                              @click=${() => cb.onServiceAction(svc.name, "start")}
                            >
                              ${t.start}
                            </button>`
                          : html`<button
                              class="ha-ui-btn"
                              ?disabled=${isBusy || !canWriteServices}
                              @click=${() =>
                                cb.onRequestConfirm({
                                  title: t.stopSvcTitle,
                                  body: t.stopSvcBody.replace("{name}", svc.name).replace("{host}", host),
                                  danger: true,
                                  onConfirm: () => cb.onServiceAction(svc.name, "stop"),
                                })}
                            >
                              ${t.stop}
                            </button>`}
                        <button
                          class="ha-ui-btn"
                          ?disabled=${isBusy || !canWriteServices}
                          @click=${() =>
                            cb.onRequestConfirm({
                              title: t.restartSvcTitle,
                              body: t.restartSvcBody.replace("{name}", svc.name).replace("{host}", host),
                              onConfirm: () => cb.onServiceAction(svc.name, "restart"),
                            })}
                        >
                          ${t.restart}
                        </button>
                      </div>
                    </div>
                  `;
                })}
              </div>
            `}
      </div>

      <!-- Logs Card -->
      <div
        style="padding:14px;border-radius:var(--faserf-radius-lg,16px);background:var(--faserf-surface,var(--surface));border:1px solid var(--faserf-border,var(--border));box-shadow:var(--faserf-shadow-1)"
      >
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px;flex-wrap:wrap">
          <strong style="font-size:0.98rem">${t.logs}</strong>
          <button class="ha-ui-btn primary" ?disabled=${state.logsLoading || !router} @click=${cb.onLoadLogs}>
            ${state.logsLoading ? t.refreshing : t.loadLogs}
          </button>
        </div>
        ${state.logsError
          ? html`<div style="color:var(--faserf-err,#dc2626);font-size:0.84rem;margin-bottom:8px">${state.logsError}</div>`
          : nothing}
        ${state.logs.length
          ? renderLogViewer({
              entries: state.logs,
              query: state.logsFilter,
              levelFilter: state.logsLevel,
              onQuery: cb.onLogsFilter,
              onLevelFilter: cb.onLogsLevel,
            })
          : renderEmptyState({ title: t.logs, subtitle: t.noLogs })}
      </div>

      <!-- Confirmation Dialog -->
      ${state.confirm
        ? html`
            <div
              role="dialog"
              aria-modal="true"
              style="position:fixed;inset:0;z-index:1000;display:flex;align-items:center;justify-content:center;background:rgba(0,0,0,0.55);backdrop-filter:blur(6px);padding:16px"
              @click=${(e: Event) => {
                if (e.target === e.currentTarget) cb.onRequestConfirm(undefined);
              }}
            >
              <div
                style="width:min(420px,100%);padding:18px;border-radius:var(--faserf-radius-lg,16px);background:var(--faserf-surface,var(--surface));border:1px solid var(--faserf-border,var(--border));box-shadow:var(--faserf-shadow-2,0 20px 50px rgba(0,0,0,0.4))"
              >
                <h3 style="margin:0 0 8px;font-size:1.05rem">${state.confirm.title}</h3>
                <p style="margin:0 0 16px;font-size:0.88rem;color:var(--faserf-text-muted,var(--muted))">${state.confirm.body}</p>
                <div style="display:flex;justify-content:flex-end;gap:8px">
                  <button class="ha-ui-btn" @click=${() => cb.onRequestConfirm(undefined)}>${t.cancel}</button>
                  <button
                    class="ha-ui-btn primary"
                    style=${state.confirm.danger ? "background:var(--faserf-err,#dc2626);color:#fff;border-color:transparent" : ""}
                    @click=${() => {
                      const fn = state.confirm?.onConfirm;
                      cb.onRequestConfirm(undefined);
                      fn?.();
                    }}
                  >
                    ${t.confirm}
                  </button>
                </div>
              </div>
            </div>
          `
        : nothing}
    </div>
  `;
}
