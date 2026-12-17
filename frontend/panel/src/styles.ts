import { css } from "lit";

/** Styles shared by the panel shell and its tabs (each shadow root needs its own copy). */
export const panelStyles = css`
  .card {
    background: var(--ha-ui-glass-bg);
    backdrop-filter: var(--ha-ui-glass-blur); -webkit-backdrop-filter: var(--ha-ui-glass-blur);
    border: 1px solid var(--ha-ui-glass-border);
    box-shadow: var(--ha-ui-glass-highlight), var(--ha-ui-shadow-soft);
    border-radius: 16px; padding: 14px;
  }
  .badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 0.75rem; font-weight: 600; background: var(--success-color, #16a34a); color: #fff; }
  .badge.off { background: var(--error-color, #dc2626); }
  input, select { padding: 7px 11px; border-radius: 10px; border: 1px solid var(--ha-ui-glass-border); background: var(--ha-ui-glass-bg); color: var(--primary-text-color); font: inherit; }
  input[type="checkbox"] { padding: 0; }
  button { border: 1px solid var(--ha-ui-glass-border); border-radius: 10px; padding: 7px 14px; cursor: pointer; background: var(--primary-color); color: var(--text-primary-color, #fff); font: inherit; font-weight: 600; transition: transform var(--ha-ui-spring-fast), opacity 160ms ease; }
  button:hover:not(:disabled) { transform: translate3d(0, -1px, 0); opacity: 0.92; }
  button:disabled { opacity: 0.5; cursor: default; }
  button.secondary { background: transparent; color: var(--primary-text-color); }
  button.danger { background: var(--error-color, #dc2626); color: #fff; }
  :is(input, select, button):focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
  table { width: 100%; border-collapse: collapse; font-size: 0.88rem; }
  th, td { text-align: left; padding: 8px; border-bottom: 1px solid var(--ha-ui-glass-border); }
  td.actions { white-space: nowrap; text-align: right; }
  td.actions button { padding: 4px 10px; margin-left: 6px; }
  .toolbar { display: flex; flex-wrap: wrap; gap: 8px; align-items: end; margin-bottom: 12px; }
  .toolbar .grow { flex: 1 1 200px; }
  label { display: flex; flex-direction: column; gap: 4px; font-size: 0.85rem; }
  label.inline { flex-direction: row; align-items: center; gap: 6px; }
  .muted { color: var(--secondary-text-color); font-size: 0.82rem; }
  .err { color: var(--error-color, #dc2626); margin-bottom: 12px; }
  p { margin: 0 0 12px; }
  form p { margin: 0; }
  .sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
  .row { display: flex; gap: 12px; }
  .field { display: flex; flex-direction: column; gap: 4px; }
  .row > .field { flex: 1; }
  .row > label.inline { flex: none; }
  .note { display: inline-block; max-width: 28ch; white-space: normal; text-align: right; }
  fieldset { border: 0; margin: 0; padding: 0; }
  legend { padding: 0; margin-bottom: 4px; font-size: 0.85rem; }
  form { display: flex; flex-direction: column; gap: 12px; }
  .buttons { display: flex; justify-content: flex-end; gap: 8px; }
`;
