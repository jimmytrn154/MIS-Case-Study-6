import { existsSync, readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";
import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { viteSingleFile } from "vite-plugin-singlefile";

// The browser only ever talks to our backend through /api; no API key in frontend code.
//
// Replay build (CLAUDE.md §13): VITE_REPLAY=1 → one self-contained HTML file. Private assets (downscaled product
// photos, reviewed try-on previews) are read at build time from REPLAY_PRIVATE_DIR (default
// ~/Documents/ua-private/replay, outside the repo; written by `python -m backend.export_replay_assets`). They are
// never in git. Outside the replay build the module is empty.
const REPLAY = process.env.VITE_REPLAY === "1";
const PRIVATE_DIR = process.env.REPLAY_PRIVATE_DIR || join(homedir(), "Documents", "ua-private", "replay");

function replayPrivate(): Plugin {
  const id = "virtual:replay-private";
  return {
    name: "replay-private",
    resolveId: (source) => (source === id ? "\0" + id : null),
    load(source) {
      if (source !== "\0" + id) return null;
      const file = join(PRIVATE_DIR, "replay_assets.json");
      if (!REPLAY || !existsSync(file)) {
        if (REPLAY) this.warn(`no ${file}: replay build without product photos or try-on previews`);
        return "export default { images: {}, tryon: [] };";
      }
      return `export default ${readFileSync(file, "utf-8")};`;
    },
  };
}

export default defineConfig({
  plugins: [react(), tailwindcss(), replayPrivate(), ...(REPLAY ? [viteSingleFile()] : [])],
  server: {
    port: 5173,
    proxy: { "/api": "http://127.0.0.1:8000", "/images": "http://127.0.0.1:8000" },
  },
  ...(REPLAY ? { build: { outDir: "dist/replay-build", emptyOutDir: true, chunkSizeWarningLimit: 100000 } } : {}),
});
