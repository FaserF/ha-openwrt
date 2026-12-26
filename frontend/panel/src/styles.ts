import { css } from "lit";

/** Styles shared by the panel shell and its tabs (each shadow root needs its own copy). */
export const panelStyles = css`
  .card {
    background: var(--faserf-surface, var(--card-background-color));
    border: 1px solid var(--faserf-border, var(--divider-color));
    box-shadow: var(--faserf-shadow-1, none);
    border-radius: var(--faserf-radius-lg, 16px);
    padding: 14px;
  }
  .badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 0.75rem; font-weight: 600; background: var(--faserf-ok, var(--success-color)); color: var(--faserf-on-accent, var(--surface)); }
  .badge.off { background: var(--faserf-err, var(--error-color)); }
  input, select { min-height: 44px; padding: 7px 11px; border-radius: 10px; border: 1px solid var(--faserf-border, var(--divider-color)); background: var(--faserf-surface, var(--card-background-color)); color: var(--faserf-text, var(--primary-text-color)); font: inherit; box-sizing: border-box; }
  input[type="checkbox"] { min-height: 20px; width: 20px; padding: 0; }
  button { min-height: 44px; border: 1px solid var(--faserf-border, var(--divider-color)); border-radius: 10px; padding: 7px 14px; cursor: pointer; background: var(--faserf-accent, var(--primary-color)); color: var(--faserf-on-accent, var(--text-primary-color, var(--surface))); font: inherit; font-weight: 600; transition: transform 160ms var(--faserf-spring, ease), opacity 160ms ease; }
  button:hover:not(:disabled) { transform: translate3d(0, -1px, 0); opacity: 0.92; }
  button:disabled { opacity: 0.5; cursor: default; }
  button.secondary { background: transparent; color: var(--faserf-text, var(--primary-text-color)); }
  button.danger { background: var(--faserf-err, var(--error-color)); color: var(--faserf-on-accent, var(--surface)); }
  :is(input, select, button):focus-visible { outline: 2px solid var(--faserf-accent, var(--primary-color)); outline-offset: 2px; }
  @media (prefers-reduced-motion: reduce) {
    button { transition: none; }
    button:hover:not(:disabled) { transform: none; }
  }
  table { width: 100%; border-collapse: collapse; font-size: 0.88rem; }
  th, td { text-align: left; padding: 10px 8px; border-bottom: 1px solid var(--faserf-border, var(--divider-color)); }
  td.actions { white-space: nowrap; text-align: right; }
  td.actions button { min-height: 36px; padding: 4px 12px; margin-left: 6px; }
  .toolbar { display: flex; flex-wrap: wrap; gap: 8px; align-items: end; margin-bottom: 12px; }
  .toolbar .grow { flex: 1 1 200px; }
  label { display: flex; flex-direction: column; gap: 4px; font-size: 0.85rem; }
  label.inline { flex-direction: row; align-items: center; gap: 6px; }
  .muted { color: var(--faserf-text-muted, var(--secondary-text-color)); font-size: 0.82rem; }
  .err { color: var(--faserf-err, var(--error-color)); margin-bottom: 12px; }
  p { margin: 0 0 12px; }
  form p { margin: 0; }
  .sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
  .row { display: flex; gap: 12px; flex-wrap: wrap; }
  .field { display: flex; flex-direction: column; gap: 4px; }
  .row > .field { flex: 1 1 160px; }
  .row > label.inline { flex: none; }
`;

/** View-level layout styles imported by the root OpenWrtPanel shadow root. */
export const openwrtViewStyles = css`
  .ow-stack { display: flex; flex-direction: column; gap: 12px; }
  .ow-stack-lg { display: flex; flex-direction: column; gap: 14px; }
  .ow-home-stack { display: flex; flex-direction: column; gap: 12px; margin-bottom: 14px; }
  .ow-grid-routers { display: grid; grid-template-columns: repeat(auto-fit, minmax(290px, 1fr)); gap: 12px; }
  .ow-grid-wifi { display: grid; grid-template-columns: repeat(auto-fit, minmax(270px, 1fr)); gap: 12px; }
  .ow-wifi-stats { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; font-size: 0.8rem; padding-top: 6px; border-top: 1px solid var(--faserf-border, var(--border)); }
  .ow-card { padding: 14px; border-radius: var(--faserf-radius-lg, 16px); background: var(--faserf-surface, var(--surface)); border: 1px solid var(--faserf-border, var(--border)); box-shadow: var(--faserf-shadow-1); }
  .ow-card-sm { padding: 12px; border-radius: var(--faserf-radius-lg, 16px); background: var(--faserf-surface, var(--surface)); border: 1px solid var(--faserf-border, var(--border)); box-shadow: var(--faserf-shadow-1); }
  .ow-card-col { display: flex; flex-direction: column; gap: 8px; }
  .ow-row-between { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; }
  .ow-row-top { display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; }
  .ow-row-top-gap { display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; margin-bottom: 10px; }
  .ow-row-gap { display: flex; align-items: center; gap: 8px; }
  .ow-row-end { display: flex; justify-content: flex-end; gap: 8px; }
  .ow-actions-gap { display: flex; gap: 6px; }
  .ow-wrap-gap { display: flex; flex-wrap: wrap; gap: 6px; }
  .ow-kpi-btn { text-align: left; cursor: pointer; font: inherit; color: inherit; }
  .ow-kpi-flex { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
  @media (max-width: 519px) { .ow-kpi-flex { grid-column: 1 / -1; } }
  .ow-kpi-pill { margin-top: 4px; }
  .ow-min-w { min-width: 0; }
  .ow-title-lg { font-size: 1rem; word-break: break-word; }
  .ow-title-md { font-size: 0.98rem; font-weight: 700; }
  .ow-title-sm { font-size: 0.88rem; }
  .ow-sub { font-size: 0.78rem; color: var(--faserf-text-muted, var(--muted)); margin-top: 2px; }
  .ow-sub-xs { font-size: 0.74rem; color: var(--faserf-text-muted, var(--muted)); }
  .ow-sub-xxs { font-size: 0.72rem; color: var(--faserf-text-muted, var(--muted)); }
  .ow-sub-plain { font-size: 0.78rem; color: var(--faserf-text-muted, var(--muted)); }
  .ow-sub-sm { font-size: 0.8rem; color: var(--faserf-text-muted, var(--muted)); margin-top: 2px; }
  .ow-warn-note { font-size: 0.74rem; color: var(--faserf-warn, var(--warn)); margin-top: 4px; }
  .ow-warn-block { font-size: 0.74rem; color: var(--faserf-warn, var(--warn)); margin-top: 8px; }
  .ow-warn-inline { font-size: 0.74rem; color: var(--faserf-warn, var(--warn)); }
  .ow-err-line { color: var(--faserf-err, var(--err)); font-size: 0.84rem; margin-bottom: 8px; }
  .ow-danger-btn { background: var(--faserf-err, var(--err)); color: var(--faserf-on-accent, var(--surface)); border-color: transparent; min-height: 44px; }
  .ow-metrics-row { display: flex; justify-content: space-around; align-items: center; padding: 8px 0; gap: 8px; flex-wrap: wrap; }
  .ow-metric-cell { text-align: center; min-width: 64px; }
  .ow-metric-cell-wide { text-align: center; min-width: 72px; }
  .ow-metric-na { font-size: 1.25rem; font-weight: 800; margin-top: 4px; color: var(--faserf-text-muted, var(--muted)); font-variant-numeric: tabular-nums; }
  .ow-metric-num { font-size: 1.35rem; font-weight: 800; margin-top: 2px; font-variant-numeric: tabular-nums; }
  .ow-ifaces { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; padding-top: 8px; border-top: 1px solid var(--faserf-border, var(--border)); }
  .ow-iface-item { font-size: 0.74rem; display: inline-flex; align-items: center; gap: 4px; }
  .ow-meta-row { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; font-size: 0.74rem; color: var(--faserf-text-muted, var(--muted)); font-variant-numeric: tabular-nums; }
  .ow-svc-list { display: flex; flex-direction: column; gap: 6px; }
  .ow-svc-item { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; padding: 8px 10px; border-radius: 10px; background: var(--faserf-surface-2, var(--surface-2)); border: 1px solid var(--faserf-border, var(--border)); }
  .ow-head-gap { margin-bottom: 10px; }
  .ow-modal-backdrop { position: fixed; inset: 0; z-index: 1000; display: flex; align-items: center; justify-content: center; background: rgba(0, 0, 0, 0.55); backdrop-filter: blur(6px); padding: 16px; }
  .ow-modal-card { width: min(420px, 100%); padding: 18px; border-radius: var(--faserf-radius-lg, 16px); background: var(--faserf-surface, var(--surface)); border: 1px solid var(--faserf-border, var(--border)); box-shadow: var(--faserf-shadow-2, var(--ha-ui-shadow-float)); }
  .ow-modal-title { margin: 0 0 8px; font-size: 1.05rem; }
  .ow-modal-body { margin: 0 0 16px; font-size: 0.88rem; color: var(--faserf-text-muted, var(--muted)); }
  .ow-chip-gap { margin-left: 4px; }
  .ow-card-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 4px; }
  .ow-card-foot { display: flex; justify-content: space-between; align-items: center; margin-top: 6px; font-size: 0.78rem; gap: 6px; flex-wrap: wrap; }
  .ow-wifi-val { font-weight: 600; margin-top: 2px; font-variant-numeric: tabular-nums; }
  .ow-picker-wrap { margin-bottom: 12px; }
  .ow-picker-label { display: inline-flex; align-items: center; gap: 8px; font-size: 0.86rem; }
  .ow-picker-select { min-height: 40px; padding: 4px 10px; border-radius: 10px; border: 1px solid var(--faserf-border, var(--border)); background: var(--faserf-surface, var(--surface)); color: inherit; }
  .note { display: inline-block; max-width: 28ch; white-space: normal; text-align: right; }
  fieldset { border: 0; margin: 0; padding: 0; }
  legend { padding: 0; margin-bottom: 4px; font-size: 0.85rem; }
  form { display: flex; flex-direction: column; gap: 12px; }
  .buttons { display: flex; justify-content: flex-end; gap: 8px; }
`;
