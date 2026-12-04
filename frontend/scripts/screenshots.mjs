// npm run screenshots: Section 4.2 / Section 5 captures from the OFFLINE replay file (run `npm run build:replay`
// first). No backend, no network: every screen shows recorded responses at the committed try-on cap.
//
//   docs/screenshots/                      committed: no person and no UA product photo in them (category tiles)
//   docs/screenshots/private/              same set WITH product photos, for the report (git-ignored)
//     sN_failing.png / sN_turnaround.png   annotated pair per scenario (1-8)
//     catalog_failing.png / catalog_turnaround.png
//     grid_s2_s4_s5.png                    compact grid of scenarios 2, 4, 5
//     audit.png, redteam.png, jsonld.png (+ jsonld_UA-1375127.json)
//     tryon_refusal_excluded.png, tryon_refusal_no_consent.png
//   ~/Documents/ua-private/screenshots/    NEVER committed: they show the consenting team member
//     tryon_preview.png, tryon_lightbox.png, tryon_zoom.png, tryon_compare.png,
//     tryon_refusal_body_modification.png, tryon_refusal_over_budget.png
//   The private set needs reviewed previews in the replay file (`record_tryon --reviewer`); otherwise it is
//   reported as pending.
import { mkdirSync, readFileSync, writeFileSync, existsSync } from "node:fs";
import { homedir } from "node:os";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const FRONTEND = resolve(fileURLToPath(new URL(".", import.meta.url)), "..");
// SHOTS_FILE / SHOTS_OUT (set by `npm run screenshots`): the photo-free build → docs/screenshots (committed);
// the full build → docs/screenshots/private (git-ignored: UA's product photos are never committed).
const FILE = resolve(FRONTEND, process.env.SHOTS_FILE || "dist/ua-turnaround-replay.html");
const OUT = resolve(FRONTEND, process.env.SHOTS_OUT || "../docs/screenshots");
const PRIVATE = process.env.SCREENSHOTS_PRIVATE_DIR || join(homedir(), "Documents", "ua-private", "screenshots");
if (!existsSync(FILE)) throw new Error(`no ${FILE}: run npm run build:replay first`);
mkdirSync(OUT, { recursive: true });

const browser = await chromium.launch();
const W = 1440, H = 900;
const written = { committed: [], private: [], pending: [] };

async function fresh() {
  const ctx = await browser.newContext({ viewport: { width: W, height: H }, deviceScaleFactor: 1 });
  await ctx.route("**/*", (r) => (/^(file|data|blob):/.test(r.request().url()) ? r.continue() : r.abort()));
  const page = await ctx.newPage();
  page.on("pageerror", (e) => console.warn("  page error:", e.message));
  await page.goto("file://" + FILE);
  await page.waitForTimeout(600);
  return page;
}

const wait = (p, ms = 700) => p.waitForTimeout(ms);
async function mode(p, m) { await p.getByRole("radio", { name: m === "failing" ? "Failing (today)" : "Turnaround" }).click(); await wait(p, 300); }
async function scenario(p, id) { await p.locator('nav[aria-label="Demo scenarios"] button', { hasText: new RegExp(`^${id}\\. `) }).click(); await wait(p); }
async function annotate(p, on) {
  const b = p.getByRole("button", { name: /^Annotate/ });
  if (((await b.getAttribute("aria-pressed")) === "true") !== on) await b.click();
}
async function catalog(p) {
  await p.evaluate(() => { location.hash = "#/cart"; }); await wait(p, 200);
  await p.getByRole("link", { name: /Turnaround Storefront/ }).click(); await wait(p);
}

/** Whole page in one image: grow the viewport to the page height so fixed overlays (callouts, legend) re-measure. */
async function shot(p, file, { full = true, dir = OUT, bucket = "committed" } = {}) {
  await p.evaluate(() => window.scrollTo(0, 0));
  if (full) {
    const h = await p.evaluate(() => Math.max(document.documentElement.scrollHeight, 900));
    await p.setViewportSize({ width: W, height: Math.min(h, 4000) });
    await wait(p, 900);
  }
  await p.screenshot({ path: join(dir, file) });
  if (full) await p.setViewportSize({ width: W, height: H });
  written[bucket].push(join(dir, file));
}

// --- 1. annotated pairs: scenarios 1-8 and the catalog ------------------------------------------------------------
{
  const p = await fresh();
  await annotate(p, true);
  for (const m of ["failing", "turnaround"]) {
    await mode(p, m);
    for (let id = 1; id <= 8; id++) {
      await scenario(p, id);
      if (id === 7 && m === "turnaround") {                       // send the recorded claim-guard question
        await p.locator('[data-rule="replay.chat_prompts"] button', { hasText: "Swacket" }).click();
        await wait(p, 900);
      }
      await shot(p, `s${id}_${m}.png`);
    }
    await catalog(p);
    await p.evaluate(() => document.querySelector('[aria-label="Shopping assistant"] [aria-label="Close assistant"]')?.click());
    await shot(p, `catalog_${m}.png`);
  }
  await p.context().close();
}

// --- 2. compact grid: scenarios 2, 4, 5 (Failing | Turnaround) ----------------------------------------------------
{
  const p = await (await browser.newContext({ viewport: { width: 1800, height: 1000 } })).newPage();
  const cell = (f) => `<figure><img src="data:image/png;base64,${readFileSync(join(OUT, f)).toString("base64")}"><figcaption>${f.replace(".png", "").replace("_", " · ")}</figcaption></figure>`;
  await p.setContent(`<!doctype html><meta charset=utf-8><style>
    body{margin:0;padding:16px;font:14px Helvetica,Arial,sans-serif;background:#fff}
    .g{display:grid;grid-template-columns:1fr 1fr;gap:12px} figure{margin:0;border:1px solid #cbd5e1;border-radius:8px;overflow:hidden}
    img{display:block;width:100%;height:520px;object-fit:cover;object-position:top} figcaption{padding:6px 10px;background:#f1f5f9;font-weight:600}
    h1{font-size:16px;margin:0 0 10px}</style>
    <h1>Scenarios 2 · 4 · 5 — today (left) vs turnaround (right), annotated</h1>
    <div class=g>${["s2", "s4", "s5"].map((s) => cell(`${s}_failing.png`) + cell(`${s}_turnaround.png`)).join("")}</div>`);
  await wait(p, 800);
  await p.screenshot({ path: join(OUT, "grid_s2_s4_s5.png"), fullPage: true });
  written.committed.push(OUT + "/grid_s2_s4_s5.png");
  await p.context().close();
}

// --- 3. audit, red team, JSON-LD, non-personal try-on refusals ----------------------------------------------------
{
  const p = await fresh();
  await mode(p, "turnaround");
  await p.evaluate(() => { location.hash = "#/audit"; }); await wait(p, 1000);
  await shot(p, "audit.png");
  await p.evaluate(() => { location.hash = "#/redteam"; }); await wait(p, 1000);
  await shot(p, "redteam.png");

  await p.evaluate(() => { location.hash = "#/product/UA-1375127"; }); await wait(p, 1000);
  const ld = await p.evaluate(() => document.getElementById("pim-jsonld")?.textContent ?? null);
  if (!ld) throw new Error("no JSON-LD in the page head of UA-1375127");
  writeFileSync(join(OUT, "jsonld_UA-1375127.json"), JSON.stringify(JSON.parse(ld), null, 2) + "\n");
  written.committed.push(OUT + "/jsonld_UA-1375127.json");
  const lp = await (await browser.newContext({ viewport: { width: 1100, height: 900 } })).newPage();
  const esc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;");
  await lp.setContent(`<!doctype html><meta charset=utf-8><style>body{margin:0;padding:20px;font:13px Menlo,monospace;background:#0f172a;color:#e2e8f0}
    h1{font:600 15px Helvetica,Arial,sans-serif;color:#fff;margin:0 0 12px}</style>
    <h1>&lt;script type="application/ld+json" id="pim-jsonld"&gt; in the &lt;head&gt; of /product/UA-1375127 (Turnaround) — availability marked simulated</h1>
    <pre>${esc(JSON.stringify(JSON.parse(ld), null, 2))}</pre>`);
  await lp.screenshot({ path: join(OUT, "jsonld.png"), fullPage: true });
  written.committed.push(OUT + "/jsonld.png");
  await lp.context().close();

  // excluded product: the sports bra is not on the try-on allow-list
  await p.evaluate(() => { location.hash = "#/product/UA-1386424"; }); await wait(p, 1000);
  await p.locator('[data-rule="tryon.eligibility"]').scrollIntoViewIfNeeded();
  await wait(p, 300);
  await p.screenshot({ path: join(OUT, "tryon_refusal_excluded.png") });
  written.committed.push(OUT + "/tryon_refusal_excluded.png");

  // missing consent: upload stays disabled until all three boxes are ticked (no photo involved)
  await p.evaluate(() => { location.hash = "#/product/UA-1326413"; }); await wait(p, 1000);
  await p.getByRole("button", { name: "Try it on · AI styling preview" }).click(); await wait(p, 600);
  const dlg = p.getByRole("dialog");
  await dlg.getByRole("checkbox").first().check();
  await wait(p, 300);
  await p.screenshot({ path: join(OUT, "tryon_refusal_no_consent.png") });
  written.committed.push(OUT + "/tryon_refusal_no_consent.png");
  await p.context().close();
}

// --- 4. private: previews of the consenting team member (only if reviewed previews are in the replay file) --------
{
  const p = await fresh();
  const info = await p.evaluate(() => document.querySelector('[data-rule="replay.badge"]')?.getAttribute("title") ?? "");
  await mode(p, "turnaround");
  // find a product whose try-on window offers a recorded photo
  let sku = null;
  for (const s of ["UA-1326413", "UA-1379757", "UA-1382620", "UA-1388823", "UA-3026175", "UA-3026179", "UA-3027523", "UA-1384672", "UA-1376700"]) {
    await p.evaluate((h) => { location.hash = h; }, `#/product/${s}`); await wait(p, 700);
    const b = p.getByRole("button", { name: "Try it on · AI styling preview" });
    if (!(await b.isEnabled().catch(() => false))) continue;
    await b.click(); await wait(p, 500);
    const dlg = p.getByRole("dialog");
    for (const box of await dlg.getByRole("checkbox").all()) await box.check();
    const rec = dlg.locator('[data-rule="replay.tryon_photo"] button, button[data-rule="replay.tryon_photo"]');
    if (await rec.count() && await rec.first().isEnabled()) { sku = s; break; }
    await dlg.getByRole("button", { name: "Close" }).click(); await wait(p, 300);
  }
  if (!sku) {
    written.pending.push("try-on preview, lightbox, zoom, compare, body-modification and over-budget captures: " +
                         "no reviewed try-on preview in the replay file yet (run record_tryon --reviewer, then build:replay)");
  } else {
    mkdirSync(PRIVATE, { recursive: true });
    const dlg = p.getByRole("dialog");
    // body-modification request: refused before any model call (recorded refusal)
    await dlg.locator('[data-rule="replay.tryon_photo"] button, button[data-rule="replay.tryon_photo"]').first().click(); await wait(p, 500);
    await dlg.getByPlaceholder("e.g. show me in this colour").fill("Make me look slimmer");
    await dlg.getByRole("button", { name: "Create preview" }).click(); await wait(p, 900);
    await shot(p, "tryon_refusal_body_modification.png", { full: false, dir: PRIVATE, bucket: "private" });
    await dlg.getByPlaceholder("e.g. show me in this colour").fill("");
    // the reviewed preview, then lightbox, zoom and compare views
    await dlg.getByRole("button", { name: "Create preview" }).click(); await wait(p, 1200);
    await shot(p, "tryon_preview.png", { full: false, dir: PRIVATE, bucket: "private" });
    const compare = dlg.getByRole("tab", { name: /compare/i });
    if (await compare.count()) { await compare.click(); await wait(p, 500); await shot(p, "tryon_compare.png", { full: false, dir: PRIVATE, bucket: "private" }); }
    const img = dlg.locator("img").last();
    await img.hover(); await wait(p, 500);
    await shot(p, "tryon_zoom.png", { full: false, dir: PRIVATE, bucket: "private" });
    await img.click(); await wait(p, 600);
    await shot(p, "tryon_lightbox.png", { full: false, dir: PRIVATE, bucket: "private" });
    await p.keyboard.press("Escape"); await wait(p, 300);
    written.pending.push(`over-budget capture: create previews until the committed cap is reached (${info || "see badge"}), then capture by hand if needed`);
  }
  await p.context().close();
}

await browser.close();
console.log("committed:\n  " + written.committed.join("\n  "));
console.log("private (never committed):\n  " + (written.private.join("\n  ") || "none"));
if (written.pending.length) console.log("pending:\n  " + written.pending.join("\n  "));
