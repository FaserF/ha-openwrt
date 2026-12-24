import fs from "node:fs";
import path from "node:path";

const root = process.cwd();
fs.mkdirSync(path.join(root, "demo"), { recursive: true });
fs.copyFileSync(path.join(root, "tests/fixtures/demo-data.json"), path.join(root, "demo/demo-data.json"));
console.log("Synced demo/demo-data.json from tests/fixtures/demo-data.json");
