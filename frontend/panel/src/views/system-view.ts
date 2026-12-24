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
    <div class="ha-tab-enter ow-stack-lg">
      <!-- Reboot Card -->
      <div class="ow-card ow-row-between">
        <div>
          <div class="ow-title-md">${t.rebootRouter}</div>
          <div class="ow-sub-sm">${t.rebootDesc}</div>
          ${!canReboot
            ? html`<div class="ow-warn-note">${t.permMissing}: write_system</div>`
            : nothing}
        </div>
        <button
          class="ha-ui-btn ow-danger-btn"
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
      <div class="ow-card">
        <div class="ow-row-between ow-head-gap">
          <strong class="ow-title-md">${t.services} (${routerServices.length})</strong>
          ${!canWriteServices
            ? html`<span class="ow-warn-inline">${t.permMissing}</span>`
            : nothing}
        </div>
        ${routerServices.length === 0
          ? renderEmptyState({ title: t.services, subtitle: t.noDataHint })
          : html`
              <div class="ow-svc-list">
                ${routerServices.map((svc) => {
                  const isBusy = state.busyService === svc.name;
                  return html`
                    <div class="ow-svc-item">
                      <div class="ow-row-gap">
                        <strong class="ow-title-sm">${svc.name}</strong>
                        ${renderStatusPill(svc.running ? t.running : t.stopped, svc.running ? "pos" : "neg")}
                      </div>
                      <div class="ow-actions-gap">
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
      <div class="ow-card">
        <div class="ow-row-between ow-head-gap">
          <strong class="ow-title-md">${t.logs}</strong>
          <button class="ha-ui-btn primary" ?disabled=${state.logsLoading || !router} @click=${cb.onLoadLogs}>
            ${state.logsLoading ? t.refreshing : t.loadLogs}
          </button>
        </div>
        ${state.logsError
          ? html`<div class="ow-err-line">${state.logsError}</div>`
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
              class="ow-modal-backdrop"
              @click=${(e: Event) => {
                if (e.target === e.currentTarget) cb.onRequestConfirm(undefined);
              }}
            >
              <div class="ow-modal-card">
                <h3 class="ow-modal-title">${state.confirm.title}</h3>
                <p class="ow-modal-body">${state.confirm.body}</p>
                <div class="ow-row-end">
                  <button class="ha-ui-btn" @click=${() => cb.onRequestConfirm(undefined)}>${t.cancel}</button>
                  <button
                    class="ha-ui-btn primary ${state.confirm.danger ? "ow-danger-btn" : ""}"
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
