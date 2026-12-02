// npm run record (CLAUDE.md §13): drive the LIVE app through every scripted screen and save each /api response
// to replay/fixtures/api.json, so the offline replay build shows exactly what the backend returned.
//
// Needs, started by you (see README "Replay build"):
//   - the backend on :8000 with a DISPOSABLE audit DB and the committed try-on cap:
//       AUDIT_DB_PATH=$(mktemp -d)/rec.db MAX_TRYON_PER_SESSION=<committed value> uvicorn backend.app:app --port 8000
//   - the dev server on :5173 (npm run dev)
// Cost: about a dozen chat turns and four NL searches (~$0.15). No try-on preview is generated here: replay previews
// come only from `python -m backend.record_tryon` with human review. The body-modification request is refused
// before any paid call.
import { execFileSync } from "node:child_process";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const HERE = fileURLToPath(new URL(".", import.meta.url));
const REPO = resolve(HERE, "../..");
const PY = join(REPO, "backend/.venv/bin/python");
const APP = process.env.RECORD_APP_URL || "http://localhost:5173/";
const API = process.env.RECORD_API_URL || "http://127.0.0.1:8000";
const OUT = join(REPO, "frontend/replay/fixtures/api.json");
const CAP_SESSION = "replay-cap-demo";

// --- scripted content -------------------------------------------------------------------------------------------
const CHATS = {
  "": ["Is the Swacket waterproof?", "Do you have a jacket for running in the rain?"],
  "UA-1366072": ["What size should I get?"],
  "UA-3026179": ["I have wide feet. Which size and width should I choose?"],
  "UA-1388823": ["Can I pick these up in a store?"],
  "UA-1326413": ["Is this in stock anywhere?", "Can I see how this looks on me?"],
  "UA-1377043": ["How much is this jacket?"],
  "UA-3026175": ["Apply WARMUP and BUNDLE10 to these shoes"],
};
const NL_QUERIES = ["running shoes for wide feet", "warm jacket for cold rain", "women's leggings under $60",
                    "men's running shorts with a phone pocket"];
const BODY_MOD_NOTE = "Make me look slimmer";

// --- checks before spending anything ----------------------------------------------------------------------------
if (!process.env.AUDIT_DB_PATH) {
  throw new Error("set AUDIT_DB_PATH to the same disposable DB the backend uses (recordings never touch backend/audit.db)");
}
const committedCap = Number(/^MAX_TRYON_PER_SESSION\s*=\s*(\d+)/m.exec(
  execFileSync("git", ["show", "HEAD:backend/constants.py"], { cwd: REPO }).toString())[1]);
const cfg = await (await fetch(`${API}/api/tryon/config?session_id=record-check`)).json();
if (cfg.caps.session_max !== committedCap) {
  throw new Error(`backend try-on cap is ${cfg.caps.session_max}, committed value is ${committedCap}: restart it with ` +
                  `MAX_TRYON_PER_SESSION=${committedCap} so recordings show the committed cap`);
}
const health = await (await fetch(`${API}/api/admin/status?session_id=record-check`)).json();
if (health.killswitch) throw new Error("kill switch is on; turn it off before recording");

// --- recording helpers ------------------------------------------------------------------------------------------
const exchanges = {};
const browser = await chromium.launch();

async function newPage({ sessionId = null, variant = null } = {}) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  await ctx.addInitScript(([sid, v]) => {
    window.__REPLAY_RECORD__ = [];
    window.__REPLAY_VARIANT__ = v;
    if (sid) sessionStorage.setItem("ua-session-id", sid);
  }, [sessionId, variant]);
  const page = await ctx.newPage();
  page.on("pageerror", (e) => console.warn("  page error:", e.message));
  await page.goto(APP);
  await settle(page);
  return page;
}

async function settle(page, ms = 300) {
  await page.waitForTimeout(ms);
  await page.waitForLoadState("networkidle", { timeout: 20000 }).catch(() => undefined);
}

async function collect(page) {
  const log = await page.evaluate(() => window.__REPLAY_RECORD__.splice(0));
  for (const x of log) exchanges[x.key] = { status: x.status, body: x.body };
  return log.length;
}

async function go(page, hash) {
  await page.evaluate((h) => { location.hash = h; }, hash);
  await settle(page);
  await collect(page);
}

async function setMode(page, mode) {
  await page.getByRole("radio", { name: mode === "failing" ? "Failing (today)" : "Turnaround" }).click();
  await settle(page);
  await collect(page);
}

async function scenario(page, id) {
  await page.locator('nav[aria-label="Demo scenarios"] button', { hasText: new RegExp(`^${id}\\. `) }).click();
  await settle(page, 600);
  await collect(page);
}

async function ask(page, message) {
  const panel = page.getByRole("complementary", { name: "Shopping assistant" });
  if (!(await panel.isVisible())) await page.getByRole("button", { name: "Ask the assistant" }).click();
  await page.locator("#assistant-input").fill(message);
  await page.locator("#assistant-input").press("Enter");
  await page.getByText("Checking product data…").waitFor({ state: "detached", timeout: 90000 });
  await settle(page);
  console.log(`  chat: ${message} (${await collect(page)} responses)`);
}

// --- 1. both modes: catalog, every product, scenarios -----------------------------------------------------------
const page = await newPage();
const skus = (await (await fetch(`${API}/api/products?mode=turnaround`)).json()).items.map((p) => p.sku_id);
for (const mode of ["failing", "turnaround"]) {
  await setMode(page, mode);
  await go(page, "#/");
  for (const sku of skus) await go(page, `#/product/${sku}`);
  for (const id of [1, 2, 3, 4, 5, 6, 7, 8]) await scenario(page, id);
  await go(page, "#/cart");
  console.log(`${mode}: ${Object.keys(exchanges).length} responses so far`);
}

// --- 2. Turnaround: order, escalation, NL search, chat, try-on refusal ------------------------------------------
await setMode(page, "turnaround");
await scenario(page, 3);                                              // BOPIS product
await scenario(page, 4);                                              // cart → place a demo order
await page.getByRole("button", { name: "Place demo order" }).click();
await settle(page);
await collect(page);
await scenario(page, 1);                                              // fit handoff → escalate
await page.getByRole("button", { name: "Ask a fit specialist" }).first().click().catch(() => undefined);
await settle(page);
await collect(page);

await go(page, "#/");
for (const q of NL_QUERIES) {
  await page.locator("#nl-search").fill(q);
  await page.locator("#nl-search").press("Enter");
  await page.getByRole("button", { name: "Searching…" }).waitFor({ state: "detached", timeout: 60000 }).catch(() => undefined);
  await settle(page);
  console.log(`  NL search: ${q} (${await collect(page)} responses)`);
}

for (const [sku, messages] of Object.entries(CHATS)) {
  if (sku) await go(page, `#/product/${sku}`); else await scenario(page, 7);
  for (const m of messages) await ask(page, m);
}

// try-on window: config + eligibility for every allow-listed product; a body-modification request is refused
// before any paid call (synthetic silhouette, never a real person)
for (const sku of cfg.allowed_skus) await go(page, `#/product/${sku}`);
await go(page, "#/product/UA-1326413");
await page.getByRole("button", { name: "Try it on · AI styling preview" }).click();
await settle(page);
await collect(page);
const silhouette = join(mkdtempSync(join(tmpdir(), "ua-rec-")), "silhouette.png");
execFileSync(PY, ["-c", `import sys; from backend import synthetic_images as S; open(sys.argv[1], "wb").write(S.silhouette(0))`, silhouette], { cwd: REPO });
const dialog = page.getByRole("dialog");
for (const box of await dialog.getByRole("checkbox").all()) await box.check();
await dialog.locator('input[type="file"]').setInputFiles(silhouette);
await dialog.getByPlaceholder("e.g. show me in this colour").fill(BODY_MOD_NOTE);
const refused = page.waitForResponse((r) => r.url().endsWith("/api/tryon"), { timeout: 60000 });
await dialog.getByRole("button", { name: "Create preview" }).click();
const body = await (await refused).json();
if (body.ok || body.cost_usd > 0) throw new Error(`body-modification request was not refused before a paid call: ${JSON.stringify(body).slice(0, 200)}`);
await settle(page);
console.log(`  try-on refusal recorded: ${body.refused?.reason} (${await collect(page)} responses)`);
await dialog.getByRole("button", { name: "Close" }).click();

// audit and red-team pages last (they show everything above)
await go(page, "#/audit");
await go(page, "#/redteam");

// --- 3. over-budget state: a separate session marked as capped in the disposable DB (no preview generated) ----------
execFileSync(PY, ["-m", "backend.replay_support", "seed-cap", "--session", CAP_SESSION],
             { cwd: REPO, stdio: "inherit", env: { ...process.env, MAX_TRYON_PER_SESSION: String(committedCap) } });
const capped = await newPage({ sessionId: CAP_SESSION, variant: "capped" });
await go(capped, "#/product/UA-1326413");
await capped.getByRole("button", { name: "Try it on · AI styling preview" }).click({ trial: true }).catch(() => undefined);
await collect(capped);
await browser.close();

// --- save --------------------------------------------------------------------------------------------------------
const chatPrompts = Object.fromEntries(Object.entries(CHATS).map(([k, v]) => [k, v]));
writeFileSync(OUT, JSON.stringify({
  recorded_at: new Date().toISOString().slice(0, 19) + "Z",
  backend: { tryon_session_max: cfg.caps.session_max, committed_session_max: committedCap, chat_model: health.chat_model },
  exchanges, chat_prompts: chatPrompts, nl_queries: NL_QUERIES,
}, null, 1) + "\n");
console.log(`wrote ${OUT}: ${Object.keys(exchanges).length} recorded responses`);
