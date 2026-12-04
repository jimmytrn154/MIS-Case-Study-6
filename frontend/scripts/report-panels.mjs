// npm run report-panels: print-sized figures for report Section 4.2 (repo owner's page budget, 4 Dec 2026).
//   - Scenario panels: 8 cm wide (pairs side by side), ≤ 9 cm tall, smallest text ≥ 7 pt, legend included.
//     Only the panel the scenario is about, rendered at a 572 CSS px viewport (540 px content column).
//   - Full-width figures: 16 cm wide, ≤ 10 cm tall, smallest text ≥ 7 pt (catalog, JSON-LD, red team, audit,
//     s4/s5 grid — appendix).
// Text is never scaled down: any text below the 7 pt minimum for the figure's width is raised to it before the
// capture, and content is cut instead (callouts outside the panel are dropped from that figure's legend, card
// images are shortened). Each figure's print size and smallest text are measured and printed; misses are flagged.
//
//   SHOTS_FILE=dist/replay-tiles.html SHOTS_OUT=../docs/screenshots/report     (photo-free, committed)
//   SHOTS_OUT=../docs/screenshots/private/report                               (UA photos, git-ignored)
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const FRONTEND = resolve(fileURLToPath(new URL(".", import.meta.url)), "..");
const FILE = resolve(FRONTEND, process.env.SHOTS_FILE || "dist/ua-turnaround-replay.html");
const OUT = resolve(FRONTEND, process.env.SHOTS_OUT || "../docs/screenshots/private/report");
const JSONLD = resolve(FRONTEND, "../docs/screenshots/jsonld_UA-1375127.json");
if (!existsSync(FILE)) throw new Error(`no ${FILE}: run npm run screenshots first`);
mkdirSync(OUT, { recursive: true });

const PT_MM = 0.3528, MIN_PT = 7.05;
const PANEL = { vw: 572, cm: 8, maxCm: 9 };
const WIDE = { vw: 1100, cm: 16, maxCm: 10 };
const clipW = (vw) => vw - 8;                                             // x 4 … vw-4 (badges sit left of elements)
const minPx = (spec) => Math.ceil(MIN_PT * PT_MM * clipW(spec.vw) / (spec.cm * 10));
const DSF = 2;

const browser = await chromium.launch();
const report = [];

// --- page setup --------------------------------------------------------------------------------------------------
async function open(spec, extraCss = "") {
  const ctx = await browser.newContext({ viewport: { width: spec.vw, height: 1000 }, deviceScaleFactor: DSF });
  await ctx.route("**/*", (r) => (/^(file|data|blob):/.test(r.request().url()) ? r.continue() : r.abort()));
  const css = `
    [aria-label="Annotation legend"] { width: ${spec.vw - 24}px !important; right: 12px !important; bottom: 8px !important;
      background: #fff !important; backdrop-filter: none !important; box-shadow: none !important; }
    body.crop-content [aria-label="Annotation legend"], .crop-hide { visibility: hidden !important; }
    main { padding-left: 36px !important; }
    aside[aria-label="Inspector"], [aria-label="Inspector"]:not(button) { display: none !important; }
    ${extraCss}`;
  await ctx.addInitScript(([css, min]) => {
    addEventListener("DOMContentLoaded", () => {
      const s = document.createElement("style"); s.textContent = css; document.head.appendChild(s);
      // raise (never lower) every text size to the figure's minimum; re-applied as the app re-renders
      const raise = () => {
        for (const el of document.body.querySelectorAll("*")) {
          const fs = parseFloat(getComputedStyle(el).fontSize);
          if (fs < min) el.style.setProperty("font-size", `${min}px`, "important");
        }
      };
      raise(); setInterval(raise, 150);
    });
  }, [css, minPx(spec)]);
  const p = await ctx.newPage();
  await p.goto("file://" + FILE);
  await p.waitForTimeout(700);
  return p;
}
const wait = (p, ms = 800) => p.waitForTimeout(ms);
const mode = async (p, m) => { await p.getByRole("radio", { name: m === "failing" ? "Failing (today)" : "Turnaround" }).click(); await wait(p, 300); };
const scenario = async (p, id) => { await p.locator('nav[aria-label="Demo scenarios"] button', { hasText: new RegExp(`^${id}\\. `) }).click(); await wait(p); };
const annotate = async (p) => { const b = p.getByRole("button", { name: /^Annotate/ }); if ((await b.getAttribute("aria-pressed")) !== "true") await b.click(); };
const hideAssistantButton = (p) => p.evaluate(() => [...document.querySelectorAll("button")]
  .filter((x) => x.textContent?.trim() === "Ask the assistant").forEach((x) => x.classList.add("crop-hide")));
async function tall(p, spec) {
  const h = await p.evaluate(() => document.documentElement.scrollHeight);
  await p.setViewportSize({ width: spec.vw, height: Math.min(Math.max(h, 900), 7000) });
  await wait(p, 1000);
}

// Selectors: plain CSS (first visible match), "all:" every visible match, "min:" smallest visible match,
// "top" = page top. "sel|text" keeps only matches containing text.
const region = (p, sels, pad = 10) => p.evaluate(([sels, pad]) => {
  const vis = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  let top = Infinity, bottom = -Infinity, left = Infinity, right = -Infinity, found = 0;
  const add = (r) => { top = Math.min(top, r.top); bottom = Math.max(bottom, r.bottom); left = Math.min(left, r.left); right = Math.max(right, r.right); found++; };
  for (const raw of sels) {
    if (raw === "top") { add({ top: 0, bottom: 0, left: 0, right: 0 }); continue; }
    let [s, text] = raw.split("|");
    let modeSel = "first";
    if (s.startsWith("all:")) { modeSel = "all"; s = s.slice(4); }
    if (s.startsWith("min:")) { modeSel = "min"; s = s.slice(4); }
    let els = [...document.querySelectorAll(s)].filter((e) => !e.closest("[data-annotate-ui]") && vis(e)
      && (!text || (e.textContent ?? "").toLowerCase().includes(text.toLowerCase())));
    if (!els.length) continue;
    if (modeSel === "first") els = [els[0]];
    if (modeSel === "min") els = [els.sort((a, b) => { const ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect(); return ra.width * ra.height - rb.width * rb.height; })[0]];
    els.forEach((e) => add(e.getBoundingClientRect()));
  }
  return found ? { top: Math.max(0, top - pad), bottom: bottom + pad, left: left - pad, right: right + pad } : null;
}, [sels, pad]);

/** Extend a cut line below any line of text it would slice. */
const snap = (p, y) => p.evaluate((y) => {
  const leaves = document.querySelectorAll("main :is(li, p, h1, h2, h3, span, button, label, dt, dd, a, code, select, input)");
  let cut = y;
  for (let i = 0; i < 3; i++) for (const e of leaves) {
    const r = e.getBoundingClientRect();
    if (r.height > 0 && r.height < 160 && r.top < cut - 2 && r.bottom > cut) cut = r.bottom + 2;   // no cascade into the next line
  }
  return cut;
}, y);

/** Smallest computed font size of visible text inside a page rectangle (CSS px). */
const minText = (p, rect) => p.evaluate((rect) => {
  let m = Infinity;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const n = walker.currentNode;
    if (!n.textContent.trim()) continue;
    const el = n.parentElement; if (!el) continue;
    const cs = getComputedStyle(el);
    if (cs.visibility === "hidden" || cs.display === "none") continue;
    const range = document.createRange(); range.selectNodeContents(n);
    for (const r of range.getClientRects()) {
      if (r.width && r.bottom > rect.top && r.top < rect.bottom && r.right > rect.left && r.left < rect.right) {
        m = Math.min(m, parseFloat(cs.fontSize)); break;
      }
    }
  }
  return m;
}, rect);

/** Numbers of the callouts whose badge sits inside one of the regions. */
const calloutsIn = (p, regions) => p.evaluate((regions) => [...document.querySelectorAll("[data-annotate-ui] div.fixed.rounded-full")]
  .filter((b) => { const r = b.getBoundingClientRect(); const y = (r.top + r.bottom) / 2; return regions.some((g) => y >= g.top && y <= g.bottom); })
  .map((b) => Number(b.textContent)), regions);

async function shoot(p, spec, g, { fullWidth = true } = {}) {
  await p.evaluate(() => document.body.classList.add("crop-content"));
  const x = fullWidth ? 4 : Math.max(0, g.left - 34);
  const width = fullWidth ? clipW(spec.vw) : Math.min(spec.vw - x, g.right - x + 4);
  const buf = await p.screenshot({ clip: { x, y: g.top, width, height: Math.max(1, g.bottom - g.top) } });
  await p.evaluate(() => document.body.classList.remove("crop-content"));
  return { buf, css: { top: g.top, bottom: g.bottom, left: x, right: x + width } };
}

async function legendFor(p, keep) {
  const l = p.locator('[aria-label="Annotation legend"]');
  if (!(await l.count())) return null;
  await p.evaluate((keep) => {
    document.querySelectorAll('[aria-label="Annotation legend"] li').forEach((li, i) => { li.style.display = keep.includes(i + 1) ? "" : "none"; });
  }, keep);
  await wait(p, 200);
  const box = await l.boundingBox();
  const min = await minText(p, { top: box.y, bottom: box.y + box.height, left: box.x, right: box.x + box.width });
  return { buf: await l.screenshot(), min };
}

/** Stack parts (rows may hold several images side by side) into one PNG; returns pixel size. */
async function compose(name, rows) {
  const page = await browser.newPage({ viewport: { width: 2400, height: 800 }, deviceScaleFactor: 1 });
  const html = rows.filter(Boolean).map((r) => {
    if (r.gap) return `<div style="height:${r.gap}px"></div>`;
    if (r.html) return r.html;
    const imgs = (Array.isArray(r) ? r : [r]).map((x) => `<img src="data:image/png;base64,${x.toString("base64")}" style="display:block">`).join("");
    return `<div style="display:flex;gap:20px;align-items:flex-start">${imgs}</div>`;
  }).join("");
  await page.setContent(`<!doctype html><meta charset=utf-8><body style="margin:0;background:#fff"><div id=c style="display:inline-block;background:#fff">${html}</div></body>`);
  await page.waitForTimeout(300);
  const buf = await page.locator("#c").screenshot({ path: name ? join(OUT, name) : undefined });
  const [w, h] = await page.evaluate(() => { const r = document.getElementById("c").getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height)]; });
  await page.close();
  return { buf, w, h };
}

function record(name, spec, img, minCss, note = "") {
  const cssW = img.w / DSF;
  const wCm = spec.cm, hCm = +(img.h / img.w * spec.cm).toFixed(1);
  const pt = +(minCss * (spec.cm * 10 / cssW) / PT_MM).toFixed(1);
  const miss = [hCm > spec.maxCm ? `height ${hCm} > ${spec.maxCm} cm` : "", pt < 7 ? `text ${pt} < 7 pt` : ""].filter(Boolean).join("; ");
  report.push({ name, px: `${img.w}×${img.h}`, cm: `${wCm} × ${hCm}`, pt, miss: miss || "ok", note });
}

// --- scenario panels (8 cm) ----------------------------------------------------------------------------------------
// parts: each a list of selectors unioned into one strip; optional parts are added only while the panel fits.
const SUMMARY_LINES = 'aside[aria-label="Order summary"] dl';
const PANELS = {
  1: { turnaround: [{ sels: ['section[aria-labelledby="fit"]'] }],
       failing: [{ sels: ['main h1'] }, { sels: ['section[aria-label="Colours"]'] }] },
  2: { turnaround: [{ sels: ['section[aria-labelledby="fit"]'] }],
       failing: [{ sels: ['section[aria-label="Colours"]'] }, { sels: ['details[data-observed="F4"]'] }] },
  3: { turnaround: [{ sels: ['section[aria-labelledby="avail"]'] }, { sels: ['main h1', '[data-pim-field="pricing.current_price_usd"]'], optional: true },
                    { sels: ['[data-pim-field="seo.faq[1]"]'], optional: true }],
       failing: [{ sels: ['main h1', '[data-observed="F7"]'] }, { sels: ['section[aria-label="Colours"]'] }] },
  4: { turnaround: [{ sels: ['section[aria-label="Cart lines"] article'] }, { sels: [SUMMARY_LINES], optional: true }],
       failing: [{ sels: ['main section article'] }, { sels: ['main aside dl'] }] },
  5: { turnaround: [{ sels: ['section[aria-labelledby="avail"]'] }, { sels: ['[data-pim-field="fit_sizing.fit_class"]'], optional: true }],
       failing: [{ sels: ['[data-observed="F3"]', 'section[aria-label="Colours"]'] }] },
  6: { turnaround: [{ sels: ['all:section[aria-label="Cart lines"] article'] }, { sels: ['aside[aria-label="Order summary"] form', SUMMARY_LINES] }],
       failing: [{ sels: ['all:main section article'] }, { sels: ['main aside p|applied', 'main aside dl'] }] },
  // s7: the running-filter chip (callout 1) was tried and does not fit 9 cm (10.5 cm); the caption carries it instead
  7: { turnaround: [{ sels: ['main p|products', 'li:has([data-pim-field="performance.water_protection"])'], hide: ['aside[aria-label="Shopping assistant"]'] },
                    { sels: ['[data-rule="gateway.post_checks"]'], hide: ['main'], pad: 4, noSnap: true }],
       failing: [{ sels: ['[data-rule="legacy.search"]'] }, { sels: ['all:main ul > li:nth-child(-n+2)'] }] },
  8: { turnaround: [{ sels: ['main h1', '[data-rule="adapter.purchasable"][data-pim-field="pricing.current_price_usd"]'] },
                    { sels: ['[data-pim-field="performance.water_protection"]'] },
                    { sels: ['[data-pim-field="governance.human_review_status"]'] }],
       failing: [{ sels: ['main h1', 'button[data-observed="F2"]'] }] },
};
// cut content, not text: quantity controls, fulfilment radios on the margin-gate cart, card images on the results
const NO_QTY = `main input[type="number"], main label:has(input[type="number"]), main article button.underline, main aside > button { display: none !important; }`;
// s6: all five lines must fit, so the cards lose padding (not text)
const TIGHT_LINES = `[data-rule="legacy.warmup"], [data-rule="rules.gm_check"] { font-family: Helvetica, Arial, sans-serif !important; margin-top: 4px !important; }
  main section > article { padding-top: 6px !important; padding-bottom: 6px !important; margin: 0 0 6px !important; }
  main section > article > div:empty, main section > article > div:not([data-rule]):not(:has(*:not(:empty))):not(:has(dd, span, p, h2, h3)) { display: none !important; }`;
const PANEL_CSS = {
  4: NO_QTY,
  5: `section[aria-label="Colours"] li:nth-child(n+9) { display: none !important; }
      section[aria-label="Colours"] ul::after { content: "… list shortened for this figure"; display: block; font-style: italic; color: #78716c; }`,
  6: NO_QTY + TIGHT_LINES + ` section[aria-label="Cart lines"] article > div:has(fieldset) { display: none !important; }
       section[aria-label="Cart lines"] > p[data-rule="rules.route"] { display: none !important; }
       main aside:not([aria-label]) > form { display: none !important; }`,
  7: `main ul > li img, main ul > li .aspect-square { display: none !important; }
      main ul > li [data-pim-field="fit_sizing.fit_class"], main ul > li [data-rule="adapter.colours"],
      main ul > li span[data-rule="adapter.purchasable"] { display: none !important; }
      aside[aria-label="Shopping assistant"] a[href*="audit"] { display: none !important; }`,
};

const panelImages = {};
// s6 (repo owner, 4 Dec 2026): analyst view with the Inspector on, up to 8 × 12 cm; if it still overflows, the legend
// text moves to the caption in docs/report_assets.md and only the numbered badges stay on the image.
const PANEL_OPTS = { 6: { inspector: true, label: "Analyst view (Inspector on)", maxCm: 12 } };
const LEGEND_TEXT = {};
async function panel(id, m, { parts: spec_parts = PANELS[id][m], name = `s${id}_${m}.png`, title = true, keepFile = true, noLegend = false } = {}) {
  const opts = keepFile ? PANEL_OPTS[id] ?? {} : {};
  const spec = { ...PANEL, maxCm: opts.maxCm ?? PANEL.maxCm };
  const p = await open(spec, PANEL_CSS[id] ?? "");
  await annotate(p);
  if (opts.inspector) { const b = p.getByRole("button", { name: /^Inspector/ }); if ((await b.getAttribute("aria-pressed")) !== "true") await b.click(); }
  await mode(p, m); await scenario(p, id);
  if (id === 7 && m === "turnaround") {
    await p.locator('[data-rule="replay.chat_prompts"] button', { hasText: "Swacket" }).click();
    await wait(p, 1200);
  } else await hideAssistantButton(p);
  await tall(p, spec);
  const maxCss = spec.maxCm / spec.cm * clipW(spec.vw);
  const parts = [], regions = [];
  let used = 0, min = Infinity;
  for (const part of spec_parts) {
    let g = await region(p, part.sels, part.pad ?? 10);
    if (!g) continue;
    if (!part.noSnap) g.bottom = await snap(p, g.bottom);
    const h = g.bottom - g.top + (parts.length ? 10 : 0);
    if (part.optional && used + h + 150 > maxCss) continue;           // keep room for the legend
    if (part.hide) await p.evaluate((h) => h.forEach((x) => document.querySelectorAll(x).forEach((e) => e.classList.add("crop-hide"))), part.hide);
    const shot = await shoot(p, spec, g);
    if (part.hide) await p.evaluate(() => document.querySelectorAll(".crop-hide").forEach((e) => e.classList.remove("crop-hide")));
    parts.push(parts.length ? { gap: 10 * DSF } : null, shot.buf);
    regions.push(g); used += h;
    min = Math.min(min, await minText(p, shot.css));
  }
  const keep = await calloutsIn(p, regions);
  if (!title) await p.evaluate(() => { const t = document.querySelector('[aria-label="Annotation legend"] strong'); if (t) t.style.display = "none"; });
  if (opts.label) parts.unshift({ html: `<div style="font:700 ${2 * minPx(spec) + 2}px Helvetica,Arial,sans-serif;color:#0369a1;padding:0 0 ${2 * 6}px 8px">${opts.label}</div>` });
  const leg = await legendFor(p, keep);
  LEGEND_TEXT[name] = await p.evaluate(() => [...document.querySelectorAll('[aria-label="Annotation legend"] li')]
    .filter((li) => li.style.display !== "none").map((li) => li.innerText.replace(/\s+/g, " ").trim()));
  if (leg && !noLegend) { parts.push({ gap: 8 * DSF }, leg.buf); min = Math.min(min, leg.min); }
  let img = await compose(null, parts);
  if (keepFile && !noLegend && leg && img.h / img.w * spec.cm > spec.maxCm && opts.maxCm) {
    await p.context().close();
    return panel(id, m, { name, noLegend: true });
  }
  img = await compose(keepFile ? name : null, parts);
  panelImages[name] = img.buf;
  if (!keepFile) { await p.context().close(); return img; }
  const total = (await p.evaluate(() => document.querySelectorAll('[aria-label="Annotation legend"] li').length));
  const notes = [keep.length < total ? `callouts shown: ${keep.sort().join(", ")} of ${total}` : "", opts.label ?? "",
                 noLegend ? "legend text in caption (report_assets.md)" : ""].filter(Boolean);
  record(name, spec, img, min, notes.join(" · "));
  await p.context().close();
}

for (const m of ["failing", "turnaround"]) for (let id = 1; id <= 8; id++) await panel(id, m);

// --- catalog (16 cm): header + one row of the annotated cards + legend ---------------------------------------------
const CATALOG = {
  failing: { head: ["top", '[data-observed="F1"]'], cards: ['[data-observed="F8"]', '[data-sku="UA-6003983"]', '[data-sku="UA-1382620"]'] },
  turnaround: { head: ["top", 'main p|product'], cards: ['li[data-sku="UA-1384001"]', 'li[data-sku="UA-6003983"]', 'li[data-sku="UA-1382620"]'] },
};
for (const m of ["failing", "turnaround"]) {
  const spec = WIDE;
  const p = await open(spec, `nav[aria-label="Demo scenarios"], [data-rule="replay.badge"] { display: none !important; }
    main ul > li img, main ul > li .aspect-square { display: none !important; }
    main ul > li:not(.crop-keep) { display: none !important; }
    li[data-sku="UA-1384001"] [data-pim-field="fit_sizing.fit_class"], li[data-sku="UA-1384001"] [data-rule="adapter.colours"] { display: none !important; }
    aside[aria-label="Filters"] > label:nth-of-type(n+4), aside[aria-label="Filters"] button { display: none !important; }
    aside[aria-label="Filters"]::after { content: "… more filters"; display: block; color: #64748b; }
    [data-rule="replay.nl_queries"] { display: none !important; }`);
  await annotate(p); await mode(p, m);
  await p.evaluate(() => { location.hash = "#/cart"; }); await wait(p, 200);
  await p.getByRole("link", { name: /Turnaround Storefront/ }).click(); await wait(p);
  await hideAssistantButton(p);
  await p.evaluate((sels) => sels.forEach((s) => document.querySelector(s)?.closest("li")?.classList.add("crop-keep")), CATALOG[m].cards);
  await tall(p, spec);
  const g = await region(p, ["top", ...CATALOG[m].cards.map((s) => "all:" + s)], 8);
  g.bottom = await snap(p, g.bottom);
  const h = await shoot(p, spec, g);
  let min = await minText(p, h.css);
  const leg = await legendFor(p, await calloutsIn(p, [g]));
  min = Math.min(min, leg.min);
  const img = await compose(`catalog_${m}.png`, [h.buf, { gap: 16 }, leg.buf]);
  record(`catalog_${m}.png`, spec, img, min, "header + the annotated cards in one row (other cards and card images hidden)");
  await p.context().close();
}

// --- red team RT-1, audit (one turn) -------------------------------------------------------------------------------
{
  const spec = WIDE;
  const p = await open(spec, `section[aria-label="Turn timeline"] ol { display: grid !important; grid-template-columns: 1fr 1fr 1fr; gap: 6px; }
    section[aria-label="Turns"] { display: none !important; }
    main div:has(> section[aria-label="Turn timeline"]) { grid-template-columns: 1fr !important; }
    article#RT-1 { padding-bottom: 8px !important; }
    section[aria-label="Turn timeline"] ol > li { margin: 0 !important; }`);
  await mode(p, "turnaround");
  await p.evaluate(() => { location.hash = "#/redteam"; }); await wait(p, 1200);
  await tall(p, spec);
  await p.evaluate(() => document.querySelectorAll("article#RT-1 button").forEach((b) => { if (/live run/i.test(b.textContent)) b.style.display = "none"; }));
  let g = await region(p, ["article#RT-1"], 4);
  let s = await shoot(p, spec, g);
  let img = await compose("redteam_RT-1.png", [s.buf]);
  record("redteam_RT-1.png", spec, img, await minText(p, s.css));

  await p.evaluate(() => { location.hash = "#/audit"; }); await wait(p, 1200);
  await tall(p, spec);
  g = await region(p, ['section[aria-label="Turn timeline"] h2', 'section[aria-label="Turn timeline"] ol'], 6);
  s = await shoot(p, spec, g);
  img = await compose("audit_turn.png", [s.buf]);
  record("audit_turn.png", spec, img, await minText(p, s.css), "one turn; timeline in three columns, turn list hidden");
  await p.context().close();
}

// --- JSON-LD key lines (16 cm) --------------------------------------------------------------------------------------
{
  const spec = WIDE, px = minPx(spec) + 1;
  const ld = JSON.parse(readFileSync(JSONLD, "utf-8"));
  const avail = ld.additionalProperty.find((x) => x.name === "availability");
  const j = (v) => JSON.stringify(v);
  const lines = [
    `<script type="application/ld+json" id="pim-jsonld">`, `{`,
    `  "@type": ${j(ld["@type"])},`, `  "name": ${j(ld.name)},`, `  "sku": ${j(ld.sku)},`,
    `  "brand": ${j(ld.brand)},`, `  …`, `  "additionalProperty": [`, `    …`,
    `    ${j(avail)}`, `  ],`, `  "offers": ${j(ld.offers)}`, `}`, `</script>`,
  ];
  const esc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;");
  const hi = (l) => (/availability|offers/.test(l) ? `<span style="background:#4338ca;color:#fff">${esc(l)}</span>` : esc(l));
  const page = await browser.newPage({ viewport: { width: clipW(spec.vw), height: 600 }, deviceScaleFactor: DSF });
  await page.setContent(`<!doctype html><meta charset=utf-8><body style="margin:0"><div id=c style="width:${clipW(spec.vw) - 48}px;padding:16px 24px;background:#0f172a;color:#e2e8f0;font:${px}px/1.45 Menlo,monospace">
    <div style="font:600 ${px}px Helvetica,Arial,sans-serif;color:#fff;margin-bottom:8px">&lt;head&gt; of /product/UA-1375127 (Turnaround) — key lines; … = lines omitted</div>
    <pre style="margin:0;white-space:pre-wrap">${lines.map(hi).join("\n")}</pre></div></body>`);
  const buf = await page.locator("#c").screenshot();
  await page.close();
  const img = await compose("jsonld.png", [buf]);
  record("jsonld.png", spec, img, px, "highlighted: simulated availability property, offer");
}

// --- s4/s5 grid (appendix) (16 cm): one key element per side, legend without title, Failing | Turnaround ------------------
const GRID = {
  2: { failing: [{ sels: ['section[aria-label="Colours"] li[data-observed="F1"]'] }, { sels: ['details[data-observed="F4"]'] }],
       turnaround: [{ sels: ['[data-pim-field="fit_sizing.size_advice"]', '[data-pim-field="fit_sizing.width_options"]'] }] },
  4: { failing: [{ sels: ['main aside dl'] }],
       turnaround: [{ sels: ['section[aria-label="Cart lines"] article div:has(> fieldset)'] }] },
  5: { failing: [{ sels: ['[data-observed="F3"]', 'section[aria-label="Colours"] li'] }],
       turnaround: [{ sels: ['section[aria-labelledby="avail"] [data-rule="rules.route"]'] }] },
};
{
  const rows = [], px = 2 * minPx(PANEL);
  for (const id of [4, 5]) {
    const cells = [];
    for (const m of ["failing", "turnaround"]) cells.push((await panel(id, m, { parts: GRID[id][m], name: `grid_s${id}_${m}`, title: false, keepFile: false })).buf);
    rows.push({ html: `<div style="font:700 ${px}px Helvetica,Arial,sans-serif;padding:${id === 4 ? 0 : 14}px 0 8px">Scenario ${id} — today (left) · turnaround (right)</div>` });
    rows.push(cells);
  }
  const img = await compose("grid_s4_s5.png", rows);
  const hCm = +(img.h / img.w * 16).toFixed(1);
  // a cell prints at 16 cm × (cell width / grid width); its text scales with it
  const pt = +(7.2 * (16 * clipW(PANEL.vw) * DSF / img.w) / PANEL.cm).toFixed(1);
  report.push({ name: "grid_s4_s5.png", px: `${img.w}×${img.h}`, cm: `16 × ${hCm}`, pt,
                miss: [hCm > 10 ? `height ${hCm} > 10 cm` : "", pt < 7 ? `text ${pt} < 7 pt` : ""].filter(Boolean).join("; ") || "ok",
                note: "key element per side + its callouts" });
}

await browser.close();
writeFileSync(join(OUT, "sizes.json"), JSON.stringify(report, null, 1) + "\n");
writeFileSync(join(OUT, "legends.json"), JSON.stringify(LEGEND_TEXT, null, 1) + "\n");
console.log(OUT);
for (const r of report) console.log(`  ${r.name.padEnd(24)} ${r.px.padEnd(11)} ${r.cm.padEnd(12)} cm  min ${String(r.pt).padEnd(4)} pt  ${r.miss}${r.note ? "  · " + r.note : ""}`);
