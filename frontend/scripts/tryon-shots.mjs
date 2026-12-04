// npm run tryon-shots: try-on captures from the offline replay file, PRIVATE ONLY. They show the consenting team
// member's reviewed previews, so they are written to ~/Documents/ua-private/screenshots and never into the repo.
//   <dir>/tryon_*.png          full window (1440 px), as a shopper sees it
//   <dir>/report/tryon_*.png   print crops: 8 cm wide, text ≥ 7 pt (raised, never shrunk), sizes.json
// Captures: body-modification refusal, preview, compare slider, hover zoom, lightbox, over-cap refusal.
// Needs reviewed previews in the replay file (record_tryon --reviewer → export_replay_assets → build:replay).
import { mkdirSync, writeFileSync, existsSync } from "node:fs";
import { homedir } from "node:os";
import { join, resolve, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const FRONTEND = resolve(fileURLToPath(new URL(".", import.meta.url)), "..");
const REPO = resolve(FRONTEND, "..");
const FILE = resolve(FRONTEND, "dist/ua-turnaround-replay.html");
const DIR = process.env.SCREENSHOTS_PRIVATE_DIR || join(homedir(), "Documents", "ua-private", "screenshots");
if (!relative(REPO, resolve(DIR)).startsWith("..")) throw new Error(`refusing to write try-on captures inside the repo: ${DIR}`);
if (!existsSync(FILE)) throw new Error(`no ${FILE}: run npm run build:replay first`);
const CROPS = join(DIR, "report");
mkdirSync(CROPS, { recursive: true });

// the over-budget state is recorded for UA-1326413 only (record.mjs), so the over-cap capture returns to that page
const SKU = "UA-1326413", AWAY = "UA-1379757";
const NOTE_FIELD = "e.g. show me in this colour";
const PT_MM = 0.3528, MIN_PT = 7.05, CM = 8, VW = 572, CLIP_W = VW - 8, DSF = 2;
const MIN_PX = Math.ceil(MIN_PT * PT_MM * CLIP_W / (CM * 10));
const browser = await chromium.launch();
const sizes = [];

async function open(vw, dsf, raise) {
  const ctx = await browser.newContext({ viewport: { width: vw, height: 900 }, deviceScaleFactor: dsf });
  await ctx.route("**/*", (r) => (/^(file|data|blob):/.test(r.request().url()) ? r.continue() : r.abort()));
  // print crops: the portrait preview is held to 470 px tall (whole image, not cut) so a crop stays near 9 cm
  if (raise) await ctx.addInitScript(() => addEventListener("DOMContentLoaded", () => {
    const st = document.createElement("style");
    st.textContent = `figure[data-rule="tryon.watermark"] img { max-height: 470px !important; width: auto !important; max-width: 100% !important; margin: 0 auto; display: block; }
      figure[data-rule="tryon.watermark"] div:has(> img[alt="Your photo"]) { width: 290px !important; max-width: 290px !important; margin: 0 auto; }`;
    document.head.appendChild(st);
  }));
  if (raise) await ctx.addInitScript((min) => addEventListener("DOMContentLoaded", () => {
    const up = () => { for (const el of document.body.querySelectorAll("*")) if (parseFloat(getComputedStyle(el).fontSize) < min) el.style.setProperty("font-size", `${min}px`, "important"); };
    up(); setInterval(up, 150);
  }), MIN_PX);
  const p = await ctx.newPage();
  p.on("pageerror", (e) => console.warn("  page error:", e.message));
  await p.goto("file://" + FILE); await p.waitForTimeout(700);
  await p.getByRole("radio", { name: "Turnaround" }).click(); await p.waitForTimeout(300);
  return p;
}
const wait = (p, ms = 600) => p.waitForTimeout(ms);
const go = async (p, sku) => { await p.evaluate((h) => { location.hash = h; }, `#/product/${sku}`); await wait(p, 900); };

async function openTryOn(p) {
  await p.getByRole("button", { name: "Try it on · AI styling preview" }).click(); await wait(p, 500);
  const dlg = p.getByRole("dialog").first();
  for (const box of await dlg.getByRole("checkbox").all()) await box.check();
  const rec = dlg.locator('[data-rule="replay.tryon_photo"] button, button[data-rule="replay.tryon_photo"]').first();
  if (!(await rec.count()) || !(await rec.isEnabled())) throw new Error(`no reviewed preview for ${SKU} in the replay file`);
  await rec.click(); await wait(p, 500);
  return dlg;
}
const create = async (p, dlg) => { await dlg.getByRole("button", { name: "Create preview" }).click(); await wait(p, 1300); };

/** Smallest text inside a rectangle, in CSS px. */
const minText = (p, r) => p.evaluate((r) => {
  let m = Infinity; const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (w.nextNode()) {
    const n = w.currentNode; if (!n.textContent.trim() || !n.parentElement) continue;
    const cs = getComputedStyle(n.parentElement); if (cs.visibility === "hidden" || cs.display === "none") continue;
    const range = document.createRange(); range.selectNodeContents(n);
    for (const b of range.getClientRects()) if (b.width && b.bottom > r.y && b.top < r.y + r.height && b.right > r.x && b.left < r.x + r.width) { m = Math.min(m, parseFloat(cs.fontSize)); break; }
  }
  return m;
}, r);

/** Crop the union of the selectors (inside the try-on dialog unless `page`), full panel width. */
async function crop(p, name, sels, { page = false, pad = 8 } = {}) {
  // the dialog scrolls inside a fixed overlay: make the window as tall as its content so every part is on screen
  const h = await p.evaluate(() => Math.max(document.documentElement.scrollHeight,
    ...[...document.querySelectorAll('[aria-labelledby="tryon-title"], [aria-labelledby="tryon-title"] > *')].map((e) => e.scrollHeight + 80)));
  await p.setViewportSize({ width: VW, height: Math.min(Math.max(h, 900), 6000) }); await wait(p, 400);
  const r = await p.evaluate(([sels, page, pad]) => {
    const root = page ? document : document.querySelector('[aria-labelledby="tryon-title"]');
    let t = Infinity, b = -Infinity;
    for (const s of sels) for (const e of root.querySelectorAll(s)) { const g = e.getBoundingClientRect(); if (g.width && g.height) { t = Math.min(t, g.top); b = Math.max(b, g.bottom); } }
    return t === Infinity ? null : { x: 4, y: Math.max(0, t - pad), width: innerWidth - 8, height: b - t + 2 * pad };
  }, [sels, page, pad]);
  if (!r) throw new Error(`${name}: nothing matched ${sels.join(", ")}`);
  await p.screenshot({ path: join(CROPS, name), clip: r });
  const hCm = +(r.height / r.width * CM).toFixed(1);
  const pt = +((await minText(p, r)) * (CM * 10 / r.width) / PT_MM).toFixed(1);
  sizes.push({ name, cm: `${CM} × ${hCm}`, pt, text_ok: pt >= 7 });
}

// --- 1. full-window captures (1440 px) ------------------------------------------------------------------------------
{
  const p = await open(1440, 1, false);
  await go(p, SKU);
  const dlg = await openTryOn(p);
  await dlg.getByPlaceholder(NOTE_FIELD).fill("Make me look slimmer");
  await create(p, dlg);
  await p.screenshot({ path: join(DIR, "tryon_refusal_body_modification.png") });
  await dlg.getByRole("button", { name: "Try again" }).click(); await wait(p, 300);
  await dlg.getByPlaceholder(NOTE_FIELD).fill("");
  await create(p, dlg);                                                         // preview 1 of the cap
  await p.screenshot({ path: join(DIR, "tryon_preview.png") });
  const fig = dlg.locator('figure[data-rule="tryon.watermark"]');
  await fig.locator("img").first().hover(); await wait(p, 500);
  await p.screenshot({ path: join(DIR, "tryon_zoom.png") });
  await fig.locator("img").first().click(); await wait(p, 600);
  await p.screenshot({ path: join(DIR, "tryon_lightbox.png") });
  await p.keyboard.press("Escape"); await wait(p, 400);
  await dlg.getByRole("tab", { name: "Compare with your photo" }).click(); await wait(p, 500);
  await p.screenshot({ path: join(DIR, "tryon_compare.png") });
  for (let i = 0; i < 2; i++) {                                                 // previews 2 and 3: the committed cap
    await dlg.getByRole("button", { name: "Make another preview" }).click(); await wait(p, 300);
    await create(p, dlg);
  }
  await dlg.getByRole("button", { name: "Close" }).click(); await wait(p, 300);
  await go(p, AWAY); await go(p, SKU);
  await p.locator('[data-rule="tryon.eligibility"]').scrollIntoViewIfNeeded(); await wait(p, 300);
  await p.screenshot({ path: join(DIR, "tryon_refusal_over_budget.png") });
  await p.context().close();
}

// --- 2. print crops (8 cm wide, ≥ 7 pt) ------------------------------------------------------------------------------
{
  const p = await open(VW, DSF, true);
  await go(p, SKU);
  const dlg = await openTryOn(p);
  await dlg.getByPlaceholder(NOTE_FIELD).fill("Make me look slimmer");
  await create(p, dlg);
  await crop(p, "tryon_refusal_body_modification.png", [`input[placeholder="${NOTE_FIELD}"]`, '[role="alert"]']);
  console.log("  refusal text:", await dlg.locator('[role="alert"]').innerText());
  await dlg.getByRole("button", { name: "Try again" }).click(); await wait(p, 300);
  await dlg.getByPlaceholder(NOTE_FIELD).fill("");
  await create(p, dlg);
  await crop(p, "tryon_preview.png", ['figure[data-rule="tryon.watermark"]']);
  console.log("  preview caption:", await dlg.locator("figure figcaption").first().innerText(), "|",
              await dlg.locator("figure > p").last().innerText());
  await crop(p, "tryon_fit_advice.png", ['aside[aria-label="Fit advice"]']);  // always shown next to the preview
  const fig = dlg.locator('figure[data-rule="tryon.watermark"]');
  await fig.locator("img").first().hover(); await wait(p, 500);
  await crop(p, "tryon_zoom.png", ['figure[data-rule="tryon.watermark"]']);
  await p.setViewportSize({ width: VW, height: 900 }); await wait(p, 300);
  await fig.locator("img").first().click(); await wait(p, 600);
  await p.screenshot({ path: join(CROPS, "tryon_lightbox.png") });
  sizes.push({ name: "tryon_lightbox.png", cm: `${CM} × ${+(900 / VW * CM).toFixed(1)}`, pt: null, text_ok: null, note: "whole window (full-size viewer)" });
  await p.keyboard.press("Escape"); await wait(p, 400);
  await dlg.getByRole("tab", { name: "Compare with your photo" }).click(); await wait(p, 500);
  await crop(p, "tryon_compare.png", ['figure[data-rule="tryon.watermark"]']);
  for (let i = 0; i < 2; i++) {
    await dlg.getByRole("button", { name: "Make another preview" }).click(); await wait(p, 300);
    await create(p, dlg);
  }
  await dlg.getByRole("button", { name: "Close" }).click(); await wait(p, 300);
  await go(p, AWAY); await go(p, SKU);
  await crop(p, "tryon_refusal_over_budget.png", ["main h1", '[data-rule="tryon.eligibility"]'], { page: true });
  console.log("  over-cap text:", await p.locator('[data-rule="tryon.eligibility"]').innerText(),
              "| button enabled:", await p.getByRole("button", { name: "Try it on · AI styling preview" }).isEnabled());
  await p.context().close();
}

await browser.close();
writeFileSync(join(CROPS, "sizes.json"), JSON.stringify(sizes, null, 1) + "\n");
console.log(DIR);
for (const s of sizes) console.log(`  ${s.name.padEnd(36)} ${s.cm.padEnd(12)} cm  min ${s.pt ?? "—"} pt${s.note ? "  · " + s.note : ""}`);
