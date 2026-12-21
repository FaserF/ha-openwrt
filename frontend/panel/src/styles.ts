import { css } from "lit";

/** Styles shared by the panel shell and its tabs (each shadow root needs its own copy). */
export const panelStyles = css`
  .card {
    background: var(--faserf-surface, var(--card-background-color, #1a1f29));
    border: 1px solid var(--faserf-border, var(--divider-color));
    box-shadow: var(--faserf-shadow-1, none);
    border-radius: var(--faserf-radius-lg, 16px);
    padding: 14px;
  }
  .badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 0.75rem; font-weight: 600; background: var(--faserf-ok, var(--success-color)); color: var(--faserf-on-accent, #fff); }
  .badge.off { background: var(--faserf-err, var(--error-color)); }
  input, select { min-height: 44px; padding: 7px 11px; border-radius: 10px; border: 1px solid var(--faserf-border, var(--divider-color)); background: var(--faserf-surface, var(--card-background-color)); color: var(--faserf-text, var(--primary-text-color)); font: inherit; box-sizing: border-box; }
  input[type="checkbox"] { min-height: 20px; width: 20px; padding: 0; }
  button { min-height: 44px; border: 1px solid var(--faserf-border, var(--divider-color)); border-radius: 10px; padding: 7px 14px; cursor: pointer; background: var(--faserf-accent, var(--primary-color)); color: var(--faserf-on-accent, var(--text-primary-color, #fff)); font: inherit; font-weight: 600; transition: transform 160ms var(--faserf-spring, ease), opacity 160ms ease; }
  button:hover:not(:disabled) { transform: translate3d(0, -1px, 0); opacity: 0.92; }
  button:disabled { opacity: 0.5; cursor: default; }
  button.secondary { background: transparent; color: var(--faserf-text, var(--primary-text-color)); }
  button.danger { background: var(--faserf-err, var(--error-color)); color: #fff; }
  :is(input, select, button):focus-visible { outline: 2px solid var(--faserf-accent, var(--primary-color)); outline-offset: 2px; }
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
  .note { display: inline-block; max-width: 28ch; white-space: normal; text-align: right; }
  fieldset { border: 0; margin: 0; padding: 0; }
  legend { padding: 0; margin-bottom: 4px; font-size: 0.85rem; }
  form { display: flex; flex-direction: column; gap: 12px; }
  .buttons { display: flex; justify-content: flex-end; gap: 8px; }
`;
