// Runs before packing: a package without its dashboard would install but show nothing.
import fs from "node:fs";
import path from "node:path";
import { PKG, VERSION } from "./core.js";

const problems = [];
if (!fs.existsSync(path.join(PKG, "dashboard", "index.html"))) problems.push("dashboard is not built. Run: npm run build");
if (!fs.readFileSync(path.join(PKG, "app", "core", "config.py"), "utf8").includes(`"${VERSION}"`)) problems.push(`app/core/config.py does not say version ${VERSION}`);
if (problems.length) {
  console.error(problems.join("\n"));
  process.exit(1);
}
