import { statSync } from "node:fs";
import { join } from "node:path";

for (const { file, maxKb, label } of [
  { file: "../custom_components/openwrt/static/dashboard/openwrt.js.gz", maxKb: 40, label: "dashboard" },
  { file: "../custom_components/openwrt/static/panel/openwrt-panel.js.gz", maxKb: 80, label: "panel" }
]) {
  const kb = statSync(join(process.cwd(), file)).size / 1024;
  console.log(`${label}: ${kb.toFixed(2)} KB gz (budget ${maxKb} KB)`);
  if (kb > maxKb) process.exit(1);
}
