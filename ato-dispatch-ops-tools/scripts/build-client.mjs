// Bundle the React client with esbuild into client/dist/bundle.js.
import * as esbuild from "esbuild";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { cpSync, mkdirSync } from "node:fs";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const outDir = join(root, "client", "dist");
mkdirSync(outDir, { recursive: true });

await esbuild.build({
  entryPoints: [join(root, "client", "src", "main.tsx")],
  bundle: true,
  minify: true,
  outfile: join(outDir, "bundle.js"),
  platform: "browser",
  target: ["es2022"],
  loader: { ".tsx": "tsx", ".ts": "ts" },
});

cpSync(join(root, "client", "index.html"), join(outDir, "index.html"));
console.log("client bundle written to", outDir);
