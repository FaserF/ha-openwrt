import { css } from "lit";

/**
 * Shared glassmorphic cards, pills, hero surfaces, modals, and skeleton loaders.
 */
export const haUiPrimitiveStyles = css`
  .ha-glass-card,
  .ha-ui-card {
    background: var(--ha-ui-glass-bg);
    border: 1px solid var(--ha-ui-glass-border);
    border-radius: var(--card-radius, 14px);
    box-shadow: var(--ha-ui-glass-highlight), var(--ha-card-box-shadow, 0 4px 18px rgba(0, 0, 0, 0.08));
    backdrop-filter: var(--ha-ui-glass-blur);
    -webkit-backdrop-filter: var(--ha-ui-glass-blur);
    padding: 16px;
    margin-bottom: 12px;
    contain: layout style;
    transition:
      transform var(--ha-ui-spring-fast),
      border-color 160ms ease,
      box-shadow 180ms ease;
  }

  .ha-glass-card.interactive:hover,
  .ha-ui-card.interactive:hover {
    border-color: color-mix(in srgb, var(--accent) 44%, var(--ha-ui-glass-border));
    box-shadow: var(--ha-ui-glass-highlight), var(--ha-ui-shadow-float);
    transform: translate3d(0, -2px, 0);
  }

  .ha-glass-card.interactive:active,
  .ha-ui-card.interactive:active {
    transform: translate3d(0, 0, 0) scale(0.985);
  }

  .ha-hero-card {
    position: relative;
    overflow: hidden;
    background:
      radial-gradient(
        120% 90% at 10% 0%,
        color-mix(in srgb, var(--accent) 16%, transparent) 0%,
        transparent 60%
      ),
      var(--ha-ui-glass-elevated);
    border: 1px solid color-mix(in srgb, var(--accent) 24%, var(--ha-ui-glass-border));
    border-radius: calc(var(--card-radius, 14px) + 2px);
    box-shadow: var(--ha-ui-glass-highlight), var(--ha-ui-shadow-soft);
    backdrop-filter: var(--ha-ui-glass-blur);
    -webkit-backdrop-filter: var(--ha-ui-glass-blur);
    padding: 18px 20px;
    margin-bottom: 14px;
  }

  .ha-hero-eyebrow {
    font-size: 0.74rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--muted);
  }

  .ha-hero-value {
    font-size: clamp(1.7rem, 3.6vw, 2.35rem);
    font-weight: 800;
    letter-spacing: -0.03em;
    margin: 4px 0 6px;
    line-height: 1.1;
  }

  .ha-hero-sub {
    font-size: 0.84rem;
    color: var(--muted);
  }

  .ha-ui-pill {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    font-size: 0.75rem;
    font-weight: 600;
    padding: 3px 10px;
    border-radius: 999px;
    background: var(--surface-2);
    color: var(--primary-text-color);
    border: 1px solid transparent;
    white-space: nowrap;
  }

  .ha-ui-pill.pos {
    background: rgba(16, 185, 129, 0.14);
    border-color: rgba(16, 185, 129, 0.25);
    color: var(--pos);
  }

  .ha-ui-pill.neg {
    background: rgba(239, 68, 68, 0.14);
    border-color: rgba(239, 68, 68, 0.25);
    color: var(--neg);
  }

  .ha-ui-pill.warn {
    background: rgba(245, 158, 11, 0.14);
    border-color: rgba(245, 158, 11, 0.25);
    color: var(--warn);
  }

  .ha-ui-pill.accent {
    background: color-mix(in srgb, var(--accent) 16%, transparent);
    border-color: color-mix(in srgb, var(--accent) 30%, transparent);
    color: color-mix(in srgb, var(--accent) 82%, var(--primary-text-color));
  }

  .ha-ui-btn {
    border: 1px solid var(--ha-ui-glass-border);
    border-radius: 10px;
    padding: 8px 14px;
    cursor: pointer;
    font: inherit;
    font-size: 0.84rem;
    font-weight: 600;
    background: var(--surface);
    color: var(--primary-text-color);
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    transition:
      transform 120ms var(--ha-ui-spring),
      border-color 160ms ease,
      background-color 160ms ease;
  }

  .ha-ui-btn:hover:not(:disabled) {
    border-color: var(--accent);
  }

  .ha-ui-btn:active:not(:disabled) {
    transform: scale(0.97);
  }

  .ha-ui-btn:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }

  .ha-ui-btn.primary {
    background: var(--accent);
    color: var(--accent-fg, #ffffff);
    border-color: transparent;
  }

  .ha-ui-modal-backdrop {
    position: fixed;
    inset: 0;
    z-index: 60;
    display: grid;
    place-items: center;
    padding: 16px;
    background: rgba(0, 0, 0, 0.56);
    backdrop-filter: blur(8px);
    -webkit-backdrop-filter: blur(8px);
  }

  .ha-ui-modal {
    width: min(560px, 100%);
    max-height: 86vh;
    overflow-y: auto;
    border-radius: 16px;
    background: var(--ha-ui-glass-elevated);
    border: 1px solid var(--ha-ui-glass-border);
    box-shadow: var(--ha-ui-glass-highlight), var(--ha-ui-shadow-float);
    backdrop-filter: var(--ha-ui-glass-blur);
    -webkit-backdrop-filter: var(--ha-ui-glass-blur);
    padding: 18px 20px;
    animation: ha-modal-in 240ms var(--ha-ui-spring) both;
  }

  .ha-ui-empty {
    text-align: center;
    padding: 28px 16px;
    color: var(--muted);
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 8px;
  }

  .ha-ui-empty-title {
    font-size: 0.96rem;
    font-weight: 600;
    color: var(--primary-text-color);
  }

  .ha-ui-skeleton {
    position: relative;
    overflow: hidden;
    border-radius: 12px;
    background: var(--surface-2);
    contain: strict;
  }

  .ha-ui-skeleton::after {
    content: "";
    position: absolute;
    inset: 0;
    background: linear-gradient(
      90deg,
      transparent 0%,
      color-mix(in srgb, var(--muted) 16%, transparent) 50%,
      transparent 100%
    );
    animation: ha-shimmer-gpu 1.35s var(--ha-ui-spring) infinite;
    will-change: transform;
  }

  @keyframes ha-shimmer-gpu {
    from {
      transform: translate3d(-100%, 0, 0);
    }
    to {
      transform: translate3d(100%, 0, 0);
    }
  }

  /* Shared layout, typography, and compact control utilities */
  .ha-stack { display: flex; flex-direction: column; gap: 12px; }
  .ha-stack-sm { display: flex; flex-direction: column; gap: 8px; }
  .ha-stack-xs { display: flex; flex-direction: column; gap: 4px; }
  .ha-row { display: flex; align-items: center; gap: 8px; }
  .ha-row-wrap { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .ha-row-between { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; }
  .ha-row-around { display: flex; justify-content: space-around; align-items: center; flex-wrap: wrap; gap: 16px; }
  .ha-flex-1 { flex: 1; min-width: 0; }
  .ha-divider-top { margin-top: 10px; padding-top: 10px; border-top: 1px solid var(--ha-ui-glass-border); }
  .ha-heading-sm { margin: 0; font-size: 0.96rem; font-weight: 600; }
  .ha-muted { color: var(--muted); font-size: 0.85rem; }
  .ha-caption { color: var(--muted); font-size: 0.76rem; }
  .ha-mono { font-family: var(--faserf-font-mono, "IBM Plex Mono", ui-monospace, monospace); }
  .ha-truncate { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .ha-text-pos { color: var(--pos); }
  .ha-text-warn { color: var(--warn); }
  .ha-text-neg { color: var(--neg); }
  .ha-text-accent { color: var(--accent); }
  .ha-check-label { display: inline-flex; align-items: center; gap: 6px; cursor: pointer; font-size: 0.82rem; }
  .ha-card-danger { border-color: color-mix(in srgb, var(--neg) 45%, transparent); }
  .ha-ui-btn.sm { min-height: 28px; padding: 3px 9px; font-size: 0.74rem; border-radius: 8px; }
  .ha-ui-btn.danger { color: var(--neg); }
  .ha-ui-input-code {
    width: 100%; box-sizing: border-box; font-family: var(--faserf-font-mono, "IBM Plex Mono", ui-monospace, monospace);
    font-size: 0.78rem; padding: 8px 10px; border-radius: 10px; border: 1px solid var(--ha-ui-glass-border);
    background: var(--surface-2); color: inherit;
  }
  a.ha-ui-btn { text-decoration: none; }
  .ha-card-warn { border-color: color-mix(in srgb, var(--warn) 45%, transparent); }
  .ha-kpi-value { font-size: 1.35rem; font-weight: 800; margin-top: 4px; font-variant-numeric: tabular-nums; }
  .ha-kpi-value.lg { font-size: 1.45rem; }
  .ha-kpi-value.sm { font-size: 1.15rem; }
  .ha-kpi-label { font-size: 0.74rem; color: var(--muted); }
  .ha-code-block {
    margin: 0; padding: 10px; border-radius: 10px;
    background: var(--surface-2); overflow: auto; font-size: 0.76rem;
    font-family: var(--faserf-font-mono, "IBM Plex Mono", ui-monospace, monospace);
  }
  .ha-input {
    border: 1px solid var(--ha-ui-glass-border); border-radius: 10px;
    background: var(--surface-2); color: inherit; padding: 6px 10px;
    font-size: 0.82rem; font-weight: 400; text-align: left; box-sizing: border-box;
  }
  .ha-input.full { width: 100%; }
  .ha-btn-row { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
  .ha-btn-row.end { justify-content: flex-end; }
`;
