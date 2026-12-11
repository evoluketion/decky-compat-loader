import deckyPlugin from "@decky/rollup";
import { mkdirSync, readFileSync, writeFileSync } from "fs";

// Decky ties a plugin's calls, events and settings to its name, so a dev build gets its own
// manifest and loads beside the release instead of replacing it.
function sourceRoot() {
  if (!process.env.DECKY_DEV) return ".";
  const manifest = JSON.parse(readFileSync("plugin.json", "utf-8"));
  manifest.name += " (Dev)";
  mkdirSync("out/dev-manifest", { recursive: true });
  writeFileSync("out/dev-manifest/plugin.json", JSON.stringify(manifest, null, 2) + "\n");
  return "out/dev-manifest";
}

export default deckyPlugin({}, sourceRoot());
