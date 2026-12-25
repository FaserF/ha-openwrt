import { existsSync, statSync } from "node:fs";
import { join } from "node:path";

for (const { file, maxKb, label } of [
  { file: "../custom_components/openwrt/static/dashboard/openwrt.js", maxKb: 40, label: "dashboard" },
  { file: "../custom_components/openwrt/static/panel/openwrt-panel.js", maxKb: 125, label: "panel" }
]) {
  const gz = join(process.cwd(), `${file}.gz`);
  const br = join(process.cwd(), `${file}.br`);
  if (!existsSync(gz) || !existsSync(br)) process.exit(1);
  const kb = statSync(gz).size / 1024;
  console.log(`${label}: ${kb.toFixed(2)} KB gz (budget ${maxKb} KB), br=${(statSync(br).size / 1024).toFixed(2)} KB`);
  if (kb > maxKb) process.exit(1);
}
