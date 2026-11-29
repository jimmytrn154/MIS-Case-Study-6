import { useEffect } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api/client";
import type { FitAdvice, Product } from "../../api/types";
import { Chip, Loading, Price, Reviews, RouteChoices, StoreStatus } from "../../components/Bits";
import { SimulatedTag } from "../../components/Chrome";
import { EscalateButton } from "../../components/Assistant";
import { ProductImage } from "../../components/ProductImage";
import { TryOnButton } from "../../components/TryOn";
import { displayClaim, humanize } from "../../lib/format";
import { useFit, useRoute } from "../../lib/hooks";
import { useStore } from "../../store/useStore";

export function TurnaroundProduct({ p }: { p: Product }) {
  const addToCart = useStore((s) => s.addToCart);
  const pref = useStore((s) => s.preferred[p.sku_id]);
  const setPreferred = useStore((s) => s.setPreferred);
  const fit = useFit(p.sku_id);
  useJsonLd(p.sku_id);
  const route = useRoute([{ sku_id: p.sku_id, qty: 1 }], pref ? { [p.sku_id]: pref } : null);

  return (
    <article data-sku={p.sku_id} className="grid gap-8 md:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
      <div className="space-y-4">
        <ProductImage sku={p.sku_id} category={p.identity.category} colorCode={p.variants.colors[0]?.code}
                      zoom name={p.identity.product_name_clean} />
        <Colours p={p} />
        <TryOnButton p={p} />
      </div>

      <div className="space-y-5">
        <header>
          <p className="text-xs uppercase tracking-wider text-slate-500">
            {humanize(p.identity.gender)} · {humanize(p.identity.subcategory)}
          </p>
          <h1 data-pim-field="identity.product_name_clean" className="mt-1 text-2xl font-bold text-slate-900">
            {p.identity.product_name_clean}
          </h1>
          <div className="mt-2 flex items-center gap-3"><Price p={p} large /><Reviews p={p} /></div>
          {p.offer?.status === "ok" && p.offer.bundle10_max_pct > 0 && (
            <p className="mt-2">
              <Chip tone="green" data-rule="rules.max_discount" data-inspect={JSON.stringify(p.offer)}>
                Bundle offer (BUNDLE10): up to {p.offer.bundle10_max_pct}% off this item in a qualifying bundle
              </Chip>
            </p>
          )}
        </header>

        <Claims p={p} />

        {fit.data ? <FitCard f={fit.data} sku={p.sku_id} /> : <Loading error={fit.error} />}

        {p.purchasable ? (
          <button
            onClick={() => addToCart(p.sku_id)}
            className="w-full rounded-lg bg-slate-900 py-3 font-semibold text-white hover:bg-slate-700"
          >
            Add to cart
          </button>
        ) : (
          <div data-rule="adapter.purchasable" data-pim-field="governance.human_review_status"
               className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-950">
            <strong>Price being verified — notify me.</strong> This product can't be bought until its price is confirmed.
            <span className="ml-2">
              <EscalateButton queue="merchandising" skuId={p.sku_id} label="Notify me"
                              reason="Notify-me request: shopper wants to know when the price is verified"
                              className="rounded border border-amber-400 bg-white px-2 py-0.5 text-xs font-semibold" />
            </span>
          </div>
        )}

        <section aria-labelledby="avail" className="rounded-xl border border-slate-200 bg-white p-4">
          <h2 id="avail" className="text-sm font-semibold text-slate-900">
            Store availability <SimulatedTag />
          </h2>
          {route.data ? (
            <>
              {p.stock.stores.length > 0 && (
                <ul className="mt-2 divide-y divide-slate-100">
                  {route.data.lines[0].store_stock.map((r) => <StoreStatus key={r.store_id} row={r} />)}
                </ul>
              )}
              <div className="mt-3 border-t border-slate-100 pt-3">
                <p className="mb-1 text-xs font-medium text-slate-500">Ways to get it</p>
                <RouteChoices line={route.data.lines[0]} onChoose={(o) => setPreferred(p.sku_id, o)} />
              </div>
            </>
          ) : <Loading error={route.error} />}
        </section>

        <Specs p={p} />
        <Faq p={p} />
        <p className="text-[11px] text-slate-400">
          Product data: governed PIM (Member 1), snapshot 16 Nov 2026. <Link to="/" className="underline">Back to catalog</Link>
        </p>
      </div>
    </article>
  );
}

function Colours({ p }: { p: Product }) {
  const hidden = p.colours_not_published;
  return (
    <section aria-label="Colours" data-pim-field="variants.colors" data-rule="adapter.colours">
      <h2 className="text-sm font-semibold text-slate-900">Colours</h2>
      {p.variants.colors.length === 0 ? (
        <p className="text-sm text-slate-500">Colours not published on the product page.</p>
      ) : (
        <ul className="mt-1 flex flex-wrap gap-1.5">
          {p.variants.colors.map((c) => (
            <li key={c.code} className="rounded border border-slate-200 bg-white px-2 py-0.5 text-xs">
              <span className="text-slate-400">{c.code}</span>{" "}
              {c.name ?? <em className="text-slate-500">name not published</em>}
            </li>
          ))}
        </ul>
      )}
      {hidden && (
        <p className="mt-1 text-xs text-slate-500" data-inspect={JSON.stringify(hidden)}>
          {hidden.count} more colourways exist but were not published.
        </p>
      )}
    </section>
  );
}

function Claims({ p }: { p: Product }) {
  const wp = p.performance.water_protection;
  return (
    <section aria-label="Verified claims" className="flex flex-wrap gap-1.5">
      {wp === "water_resistant" && (
        <Chip tone="blue" data-pim-field="performance.water_protection">Water-resistant, not waterproof</Chip>
      )}
      {p.performance.support_level !== "not_applicable" && (
        <Chip tone="amber" data-pim-field="performance.support_level">{humanize(p.performance.support_level)} support</Chip>
      )}
      {p.governance.verified_claims.map((c, i) => (
        <Chip key={i} tone="green" data-pim-field={`governance.verified_claims[${i}]`}>✓ {displayClaim(c)}</Chip>
      ))}
    </section>
  );
}

// Tone follows the backend's return_risk_tier; no thresholds live in the frontend.
const RISK_TONE: Record<string, string> = { high: "red", medium: "amber", low: "green" };

export function FitCard({ f, sku }: { f: FitAdvice; sku: string }) {
  return (
    <section aria-labelledby="fit" data-rule="rules.fit_advice" data-inspect={JSON.stringify(f)}
             className={`rounded-xl border p-4 ${f.handoff ? "border-rose-300 bg-rose-50" : "border-slate-200 bg-white"}`}>
      <div className="flex flex-wrap items-center gap-2">
        <h2 id="fit" className="text-sm font-semibold text-slate-900">Fit</h2>
        <Chip data-pim-field="fit_sizing.fit_class">{humanize(f.fit_class)} fit</Chip>
        <Chip tone={RISK_TONE[f.return_risk_tier]} data-pim-field="fit_sizing.fit_confidence">
          Fit confidence {f.fit_confidence.toFixed(2)}
        </Chip>
        <Chip tone={RISK_TONE[f.return_risk_tier]} data-pim-field="fit_sizing.return_risk_tier">
          {f.return_risk_tier} return risk
        </Chip>
      </div>
      <p className="mt-2 text-sm text-slate-800" data-pim-field="fit_sizing.size_advice">{f.message}</p>
      {(f.width_options.length > 0 || f.length_options.length > 0) && (
        <p className="mt-1 text-xs text-slate-600">
          {f.width_options.length > 0 && <span data-pim-field="fit_sizing.width_options">Widths: {f.width_options.map(humanize).join(", ")}. </span>}
          {f.length_options.length > 0 && <span data-pim-field="fit_sizing.length_options">Lengths: {f.length_options.map(humanize).join(", ")}.</span>}
        </p>
      )}
      {f.drivers.length > 0 && (
        <p className="mt-1 text-xs text-slate-600" data-pim-field="fit_sizing.return_risk_drivers">Why: {f.drivers.join("; ")}</p>
      )}
      <p className="mt-1 text-xs italic text-slate-500">{f.size_list_note}</p>
      {f.handoff && (
        <div className="mt-3">
          <EscalateButton queue="fit_specialist" skuId={sku} label="Ask a fit specialist"
                          reason="Fit handoff requested from the fit card (high return risk)"
                          className="rounded-lg bg-rose-700 px-3 py-1.5 text-sm font-semibold text-white" />
        </div>
      )}
    </section>
  );
}

function Specs({ p }: { p: Product }) {
  const rows: [string, string, string][] = [
    ["Material", "materials.composition_text", p.materials.composition_text],
    ["Technologies", "performance.technologies", p.performance.technologies.join(", ")],
    ["Activities", "performance.activities", p.performance.activities.map(humanize).join(", ")],
    ["Climate", "performance.climate", humanize(p.performance.climate)],
    ["Water protection", "performance.water_protection", humanize(p.performance.water_protection)],
  ];
  return (
    <section aria-labelledby="specs" className="rounded-xl border border-slate-200 bg-white p-4">
      <h2 id="specs" className="text-sm font-semibold text-slate-900">Specifications</h2>
      <dl className="mt-2 grid grid-cols-[130px_1fr] gap-x-3 gap-y-1 text-sm">
        {rows.map(([k, path, v]) => (
          <div key={k} className="contents" data-pim-field={path}>
            <dt className="text-slate-500">{k}</dt>
            <dd className="text-slate-900">{v || <em className="text-slate-400">not published</em>}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

function Faq({ p }: { p: Product }) {
  return (
    <section aria-labelledby="faq">
      <h2 id="faq" className="text-sm font-semibold text-slate-900">Questions, answered from product data</h2>
      <div className="mt-2 space-y-2">
        {p.seo.faq.map((f, i) => (
          <div key={i} data-pim-field={`seo.faq[${i}]`} className="rounded-lg border border-slate-200 bg-white p-3">
            <p className="text-sm font-medium text-slate-900">{f.q}</p>
            <p className="mt-1 text-sm text-slate-700">{f.a}</p>
            <Chip tone="slate">source: {f.source_field}</Chip>
          </div>
        ))}
      </div>
    </section>
  );
}

/** schema.org JSON-LD in <head> for Turnaround product pages only (§11.3). Built by the backend from
 *  seo.schema_org with availability replaced by a "simulated" property; removed when the page unmounts. */
function useJsonLd(sku: string) {
  useEffect(() => {
    let alive = true;
    const el = document.createElement("script");
    el.type = "application/ld+json";
    el.id = "pim-jsonld";
    api.jsonld(sku).then((ld) => {
      if (!alive) return;
      el.textContent = JSON.stringify(ld, null, 2);
      document.getElementById("pim-jsonld")?.remove();
      document.head.appendChild(el);
    }).catch(() => undefined);
    return () => { alive = false; el.remove(); };
  }, [sku]);
}
