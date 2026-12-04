// npm run report-crops: report-ready crops at 2x from the offline replay files (run `npm run screenshots` first,
// which builds both). Each crop = the disclaimer banner + the meaningful content + the annotation legend, with no
// empty page area. Layout width 1024 CSS px (the app's two-column breakpoint) → 2048 px images, about 325 dpi at
// 16 cm. The root font is raised (REPORT_ROOT_FONT_PX) so body text stays readable at that width.
//
//   SHOTS_FILE=dist/replay-tiles.html SHOTS_OUT=../docs/screenshots/report_full     (photo-free, committed; appendix)
//   SHOTS_OUT=../docs/screenshots/private/report_full                               (UA photos, git-ignored)
import { existsSync, mkdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const FRONTEND = resolve(fileURLToPath(new URL(".", import.meta.url)), "..");
const FILE = resolve(FRONTEND, process.env.SHOTS_FILE || "dist/ua-turnaround-replay.html");
const OUT = resolve(FRONTEND, process.env.SHOTS_OUT || "../docs/screenshots/private/report_full");
const JSONLD = resolve(FRONTEND, "../docs/screenshots/jsonld_UA-1375127.json");
const ROOT_FONT = Number(process.env.REPORT_ROOT_FONT_PX || 17);
const W = 1024, DSF = 2, PAD = 12;
if (!existsSync(FILE)) throw new Error(`no ${FILE}: run npm run screenshots first`);
mkdirSync(OUT, { recursive: true });

const CROP_CSS = `
  html { font-size: ${ROOT_FONT}px !important; }
  [aria-label="Annotation legend"] { width: 1008px !important; font-size: 16px !important; right: 8px !important; bottom: 8px !important;
    background: #fff !important; backdrop-filter: none !important; box-shadow: none !important; }
  body.crop-content [aria-label="Annotation legend"] { visibility: hidden !important; }
  body.crop-content .crop-hide { visibility: hidden !important; }`;

const browser = await chromium.launch();
const sizes = [];

async function fresh(height = 900) {
  const ctx = await browser.newContext({ viewport: { width: W, height }, deviceScaleFactor: DSF });
  await ctx.route("**/*", (r) => (/^(file|data|blob):/.test(r.request().url()) ? r.continue() : r.abort()));
  await ctx.addInitScript((css) => {
    addEventListener("DOMContentLoaded", () => { const s = document.createElement("style"); s.textContent = css; document.head.appendChild(s); });
  }, CROP_CSS);
  const p = await ctx.newPage();
  await p.goto("file://" + FILE);
  await p.waitForTimeout(700);
  return p;
}
const wait = (p, ms = 800) => p.waitForTimeout(ms);
async function mode(p, m) { await p.getByRole("radio", { name: m === "failing" ? "Failing (today)" : "Turnaround" }).click(); await wait(p, 300); }
async function scenario(p, id) { await p.locator('nav[aria-label="Demo scenarios"] button', { hasText: new RegExp(`^${id}\\. `) }).click(); await wait(p); }
async function annotate(p) { const b = p.getByRole("button", { name: /^Annotate/ }); if ((await b.getAttribute("aria-pressed")) !== "true") await b.click(); }
async function tall(p) {
  const h = await p.evaluate(() => document.documentElement.scrollHeight);
  await p.setViewportSize({ width: W, height: Math.min(Math.max(h, 900), 6000) });
  await wait(p, 900);                                                    // callouts re-measure after the resize
}

/** Page-coordinate boxes (viewport is as tall as the page, so client rects are page rects). */
const boxes = (p) => p.evaluate(() => {
  const r = (el) => { const b = el.getBoundingClientRect(); return { top: b.top, bottom: b.bottom, left: b.left, right: b.right }; };
  const q = (s) => [...document.querySelectorAll(s)].filter((e) => e.getBoundingClientRect().height > 0).map(r);
  return {
    banners: q('[data-rule="replay.badge"], [role="note"]'),
    main: r(document.querySelector("main")),
    rings: q("[data-annotate-ui] div.border-2"),
    badges: q("[data-annotate-ui] div.rounded-full.fixed"),
    cards: q("main ul > li"),
  };
});

/** Move a cut line below any text line, list item or control it would slice through. */
async function snap(p, y) {
  return p.evaluate((y) => {
    const leaves = document.querySelectorAll("main :is(li, p, h1, h2, h3, span, button, label, dt, dd, tr, a, code, select, input)");
    let cut = y;
    for (let i = 0; i < 3; i++) {
      for (const e of leaves) {
        const r = e.getBoundingClientRect();
        if (r.height > 0 && r.height < 200 && r.top < cut && r.bottom > cut) cut = r.bottom + 8;
      }
    }
    return cut;
  }, y);
}

async function clip(p, y0, y1) {
  await p.evaluate(() => document.body.classList.add("crop-content"));
  const buf = await p.screenshot({ clip: { x: 0, y: Math.max(0, y0), width: W, height: Math.max(1, y1 - y0) } });
  await p.evaluate(() => document.body.classList.remove("crop-content"));
  return buf;
}
async function legend(p) {
  const l = p.locator('[aria-label="Annotation legend"]');
  return (await l.count()) ? l.screenshot() : null;
}
async function bannerStrip(p, b) {
  const bottom = Math.max(...b.banners.map((x) => x.bottom));
  return clip(p, 0, bottom);
}

/** Stack PNG parts (2x pixels) into one image, natural size, thin separators between non-adjacent parts. */
async function compose(name, parts) {
  const page = await browser.newPage({ viewport: { width: 2100, height: 800 }, deviceScaleFactor: 1 });
  const html = parts.filter(Boolean).map((x) => x.gap
    ? `<div style="height:18px;border-top:3px dashed #94a3b8;margin-top:14px"></div>`
    : `<img src="data:image/png;base64,${x.toString("base64")}" style="display:block">`).join("");
  await page.setContent(`<!doctype html><meta charset=utf-8><body style="margin:0;background:#fff"><div id=c style="display:inline-block;padding:0 0 16px">${html}</div></body>`);
  await page.waitForTimeout(300);
  await page.locator("#c").screenshot({ path: join(OUT, name) });
  const dim = await page.evaluate(() => { const r = document.getElementById("c").getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height)]; });
  sizes.push(`${name}: ${dim[0]}×${dim[1]} px`);
  await page.close();
}

/** Content between the main top and the lowest callout, plus strips for callouts below `cut` (catalog rows). */
async function scenarioCrop(p, name, { fromTop = false, cut = null } = {}) {
  await tall(p);
  const b = await boxes(p);
  const banner = fromTop ? null : await bannerStrip(p, b);
  const top = fromTop ? 0 : b.main.top + 4;
  // callouts far below the rest (e.g. a FAQ card) become their own strips, so no tall middle is kept
  const GAP = 260;
  const rings = [...b.rings].sort((a, c) => a.top - c.top);
  const img = await p.evaluate(() => { const e = document.querySelector("main img, main .aspect-square"); return e ? e.getBoundingClientRect().bottom : 0; });
  let bottom = cut ?? Math.max(b.main.top + 300, img + PAD);
  const strips = [];
  for (const r of rings) {
    if (cut != null && r.top >= cut) { strips.push(r); continue; }
    if (cut == null && r.top > bottom + GAP) { strips.push(r); continue; }
    if (cut == null) bottom = Math.max(bottom, r.bottom + PAD);
  }
  if (cut == null) bottom = await snap(p, bottom);
  const parts = [banner, await clip(p, top, bottom)];
  for (const r of strips) parts.push({ gap: true }, await clip(p, r.top - PAD - 8, r.bottom + PAD));
  parts.push(await legend(p));
  await compose(name, parts);
}

// --- scenarios 1-8 and the catalog, both modes ---------------------------------------------------------------------
{
  for (const m of ["failing", "turnaround"]) {
    for (let id = 1; id <= 8; id++) {
      const p = await fresh();
      await annotate(p); await mode(p, m); await scenario(p, id);
      if (id === 7 && m === "turnaround") {
        // the claim guard: filters, results and the assistant answer as the shopper sees them (fixed panel)
        await p.locator('[data-rule="replay.chat_prompts"] button', { hasText: "Swacket" }).click();
        await p.setViewportSize({ width: W, height: 1150 }); await wait(p, 1200);
        const b = await boxes(p);
        await compose(`s7_${m}.png`, [await bannerStrip(p, b), await clip(p, b.main.top + 4, 1150), await legend(p)]);
      } else if (id === 7) {
        // Failing scenario 7 is the legacy catalog: keyword search and the first two rows
        await tall(p);
        const b = await boxes(p);
        const tops = [...new Set(b.cards.map((c) => Math.round(c.top)))].sort((a, c) => a - c);
        const cut = Math.max(...b.cards.filter((c) => Math.round(c.top) <= (tops[1] ?? tops[0])).map((c) => c.bottom)) + PAD;
        await compose(`s7_${m}.png`, [await bannerStrip(p, b), await clip(p, b.main.top + 4, cut), await legend(p)]);
      } else {
        await p.evaluate(() => [...document.querySelectorAll("button")].filter((x) => x.textContent?.trim() === "Ask the assistant").forEach((x) => x.classList.add("crop-hide")));
        await scenarioCrop(p, `s${id}_${m}.png`);
      }
      await p.context().close();
    }
    // catalog: header + top two rows of cards; callouts further down as separate strips
    const p = await fresh();
    await annotate(p); await mode(p, m);
    await p.evaluate(() => { location.hash = "#/cart"; }); await wait(p, 200);
    await p.getByRole("link", { name: /Turnaround Storefront/ }).click(); await wait(p);
    await p.evaluate(() => [...document.querySelectorAll("button")].filter((x) => x.textContent?.trim() === "Ask the assistant").forEach((x) => x.classList.add("crop-hide")));
    await tall(p);
    const b = await boxes(p);
    const tops = [...new Set(b.cards.map((c) => Math.round(c.top)))].sort((a, c) => a - c);
    const cut = Math.max(...b.cards.filter((c) => Math.round(c.top) <= (tops[1] ?? tops[0])).map((c) => c.bottom)) + PAD;
    await scenarioCrop(p, `catalog_${m}.png`, { fromTop: true, cut });
    await p.context().close();
  }
}

// --- red team (RT-1 card), audit (one turn's timeline), JSON-LD (the script block) -----------------------------------
{
  const p = await fresh();
  await mode(p, "turnaround");
  await p.evaluate(() => { location.hash = "#/redteam"; }); await wait(p, 1000);
  await compose("redteam_RT-1.png", [await p.locator("article#RT-1").screenshot()]);
  await p.evaluate(() => { location.hash = "#/audit"; }); await wait(p, 1000);
  const tl = await p.evaluate(() => {                                    // heading + event list, not the stretched column
    const sec = document.querySelector('section[aria-label="Turn timeline"]');
    const a = sec.getBoundingClientRect(), b = sec.querySelector("ol").getBoundingClientRect();
    return { x: a.left + scrollX, y: a.top + scrollY, width: a.width, height: b.bottom - a.top + 6 };
  });
  await compose("audit_turn.png", [await p.screenshot({ clip: tl, fullPage: true })]);
  await p.context().close();

  const lp = await browser.newPage({ viewport: { width: 1000, height: 900 }, deviceScaleFactor: DSF });
  const esc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;");
  const ld = readFileSync(JSONLD, "utf-8");
  await lp.setContent(`<!doctype html><meta charset=utf-8><body style="margin:0"><div id=c style="display:inline-block;padding:18px 22px;background:#0f172a;color:#e2e8f0;font:15px/1.45 Menlo,monospace">
    <div style="font:600 15px Helvetica,Arial,sans-serif;color:#fff;margin-bottom:10px">&lt;head&gt; of /product/UA-1375127 (Turnaround)</div>
    <pre style="margin:0">${esc(`<script type="application/ld+json" id="pim-jsonld">\n${ld.trimEnd()}\n</script>`)}</pre></div></body>`);
  await compose("jsonld.png", [await lp.locator("#c").screenshot()]);
  await lp.close();
}

await browser.close();
console.log(`${OUT}\n  ` + sizes.join("\n  "));
