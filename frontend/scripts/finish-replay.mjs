// Last step of `npm run build:replay`: move the single-file build to dist/ua-turnaround-replay.html (git-ignored;
// it embeds UA's product photos and any reviewed try-on previews, so it is for private submission only).
import { existsSync, readFileSync, renameSync, rmSync, statSync } from "node:fs";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const FRONTEND = resolve(fileURLToPath(new URL(".", import.meta.url)), "..");
const built = join(FRONTEND, "dist/replay-build/index.html");
// REPLAY_OUT_NAME: the photo-free build used for committed screenshots (npm run screenshots)
const out = join(FRONTEND, "dist", process.env.REPLAY_OUT_NAME || "ua-turnaround-replay.html");
if (!existsSync(built)) throw new Error(`no ${built}: run the replay build first`);
const html = readFileSync(built, "utf-8");
// a single file: no external script, stylesheet or API call left in it
const external = html.match(/<(script|link)[^>]+(src|href)="(?!data:)[^"]+"/g) ?? [];
if (external.length) throw new Error(`replay file still references external files: ${external.join(", ")}`);
if (/sk-[A-Za-z0-9_-]{20,}/.test(html)) throw new Error("replay file contains something that looks like an API key");
renameSync(built, out);
rmSync(join(FRONTEND, "dist/replay-build"), { recursive: true, force: true });
console.log(`replay file: ${out} (${(statSync(out).size / 1e6).toFixed(1)} MB)`);
