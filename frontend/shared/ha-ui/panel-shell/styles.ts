import { haPanelShellBaseStyles } from "./styles-base";
import { haPanelShellLayoutStyles } from "./styles-layout";

/**
 * Shared Adaptive Home Assistant PWA Shell styles.
 * Mobile (<960px): Sticky 56px glass topbar + floating thumb dock.
 * Desktop (>=960px): Auto-morphs into a sleek glass left navigation rail.
 */
export const haPanelShellStyles = [
  haPanelShellBaseStyles,
  haPanelShellLayoutStyles,
];
