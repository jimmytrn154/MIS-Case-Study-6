// npm run diagrams: render docs/*.mmd to docs/screenshots/<name>.svg (and .png for the report) with the local
// mermaid package in headless Chromium. Offline: no CDN, no network.
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const FRONTEND = resolve(fileURLToPath(new URL(".", import.meta.url)), "..");
const DOCS = resolve(FRONTEND, "../docs");
const OUT = join(DOCS, "screenshots");
const DIAGRAMS = ["architecture", "journey"];
mkdirSync(OUT, { recursive: true });

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1800, height: 1200 }, deviceScaleFactor: 2 });
await page.route("**/*", (r) => (r.request().url().startsWith("http") ? r.abort() : r.continue()));
await page.setContent("<!doctype html><meta charset=utf-8><body style='margin:0;background:#fff'><div id=d></div></body>");
await page.addScriptTag({ path: join(FRONTEND, "node_modules/mermaid/dist/mermaid.min.js") });

for (const name of DIAGRAMS) {
  // the .mmd files keep their %% comment blocks (report evidence); the parser gets the diagram only
  const src = readFileSync(join(DOCS, `${name}.mmd`), "utf-8").split("\n")
    .filter((l) => !l.trimStart().startsWith("%%")).join("\n");
  const svg = await page.evaluate(async ({ src, name }) => {
    window.mermaid.initialize({ startOnLoad: false, theme: "base", securityLevel: "strict",
                                flowchart: { htmlLabels: true, curve: "basis" },
                                themeVariables: { fontFamily: "Helvetica, Arial, sans-serif", fontSize: "14px" } });
    const { svg } = await window.mermaid.render(`m-${name}`, src);
    document.getElementById("d").innerHTML = svg;
    return svg;
  }, { src, name });
  writeFileSync(join(OUT, `${name}.svg`), svg);
  await page.locator("#d svg").screenshot({ path: join(OUT, `${name}.png`) });
  console.log(`docs/screenshots/${name}.svg + .png`);
}
await browser.close();
