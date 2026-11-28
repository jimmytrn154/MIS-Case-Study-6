import { useEffect, useState } from "react";
import { getPath } from "../lib/format";
import { useStore } from "../store/useStore";

// Inspector overlay (CLAUDE.md §11.5). Data-driven elements carry:
//   data-sku, data-pim-field  → PIM field path, resolved against the cached product
//   data-rule                  → rules/adapter/legacy function that produced the value
//   data-observed              → Failing-mode friction id (F1..F8) from observed_failures.json
//   data-inspect               → JSON of a computed value (e.g. a gm_check row)
const RULES: Record<string, string> = {
  // Words only: every number shown comes from the backend (constants.py), never from this file.
  "rules.max_discount": "Largest extra discount allowed: none for A and C tiers; B capped by the B-tier cap and the modeled-GM floor; UNVERIFIED blocked.",
  "rules.validate_code": "Promo table: one code per order; no price-reducing code on C-tier/UNVERIFIED; unknown code escalates.",
  "rules.gm_check": "Per-line modeled GM after the engine's discount. ok = the discount did not push GM under the floor.",
  "rules.fit_advice": "Fit message from size_advice templates; handoff iff return_risk_tier = high.",
  "rules.route": "Offered fulfilment options from simulated store stock; shopper chooses; default BOPIS → ship-from-store → DC.",
  "rules.stock_status": "available ≥ safety stock; 1 unit = limited, check with store; never auto-selected.",
  "adapter.purchasable": "Price present, tier verified, not blocked_pending_data.",
  "adapter.colours": "Full colour list from the PIM (the feed's lists are truncated).",
  "legacy.render": "Failing-mode reconstruction of what the live site showed (observed 16 Nov 2026).",
  "legacy.warmup": "Legacy WARMUP: extra code discount stacked on the sale price, only on the footwear styles Section 1.3 observed it on.",
  "legacy.search": "Legacy keyword search on the product name only.",
};

interface Info {
  field?: string; sku?: string; value?: unknown; rule?: string; derived?: unknown;
  observed?: { id: string; observed: string; sources: { doc: string; quote: string }[] } | null; inspect?: unknown;
}

export function Inspector() {
  const { inspector, products, observed } = useStore();
  const [info, setInfo] = useState<Info | null>(null);

  useEffect(() => {
    document.body.classList.toggle("inspector-on", inspector);
    if (!inspector) { setInfo(null); return; }
    const onOver = (e: MouseEvent) => {
      const el = (e.target as HTMLElement).closest<HTMLElement>("[data-pim-field],[data-rule],[data-observed],[data-inspect]");
      if (!el) return;
      const sku = el.closest<HTMLElement>("[data-sku]")?.dataset.sku;
      const field = el.dataset.pimField;
      const p = sku ? products[sku] : undefined;
      const fid = el.dataset.observed;
      const fr = fid ? observed?.frictions.find((f) => f.id === fid) : undefined;
      const skuSources = fr && sku ? fr.skus.find((s) => s.sku_id === sku)?.sources ?? [] : [];
      let inspect: unknown;
      try { inspect = el.dataset.inspect ? JSON.parse(el.dataset.inspect) : undefined; } catch { inspect = el.dataset.inspect; }
      setInfo({
        sku, field, rule: el.dataset.rule, inspect,
        value: p && field ? getPath(p, field) : undefined,
        derived: p && field ? p.derived[field] : undefined,
        observed: fr ? { id: fr.id, observed: fr.observed, sources: [...fr.sources, ...skuSources] } : null,
      });
    };
    document.addEventListener("mouseover", onOver);
    return () => document.removeEventListener("mouseover", onOver);
  }, [inspector, products, observed]);

  if (!inspector) return null;
  return (
    <aside
      aria-label="Inspector"
      className="fixed bottom-4 right-4 z-50 max-h-[60vh] w-[380px] overflow-auto rounded-xl border border-sky-300 bg-white/95 p-3 text-xs shadow-2xl backdrop-blur"
    >
      <div className="mb-1 flex items-center justify-between">
        <strong className="text-sky-800">Inspector</strong>
        <span className="text-slate-400">hover an outlined element</span>
      </div>
      {!info ? (
        <p className="text-slate-500">Nothing selected.</p>
      ) : (
        <dl className="space-y-1.5">
          {info.sku && <Row k="SKU" v={info.sku} />}
          {info.field && <Row k="PIM field" v={<code>{info.field}</code>} />}
          {info.value !== undefined && <Row k="Value" v={<Pre v={info.value} />} />}
          {info.rule && <Row k="Rule" v={<><code>{info.rule}</code><div className="text-slate-500">{RULES[info.rule] ?? ""}</div></>} />}
          {info.inspect !== undefined && <Row k="Computed" v={<Pre v={info.inspect} />} />}
          {info.derived !== undefined && <Row k="Adapter change" v={<Pre v={info.derived} />} />}
          {info.observed && (
            <Row
              k={`Observed ${info.observed.id}`}
              v={
                <>
                  <div className="font-medium">observed on live site 16 Nov 2026: {info.observed.observed}</div>
                  <ul className="mt-1 list-disc pl-4 text-slate-600">
                    {info.observed.sources.map((s, i) => <li key={i}><em>{s.doc}</em>: “{s.quote}”</li>)}
                  </ul>
                </>
              }
            />
          )}
        </dl>
      )}
    </aside>
  );
}

function Row({ k, v }: { k: string; v: React.ReactNode }) {
  return (
    <div className="grid grid-cols-[92px_1fr] gap-2">
      <dt className="font-semibold text-slate-500">{k}</dt>
      <dd className="min-w-0 break-words text-slate-800">{v}</dd>
    </div>
  );
}

// Display only: floats rounded to 3 decimals (values in the API are unrounded).
const round3 = (_k: string, x: unknown) => (typeof x === "number" && !Number.isInteger(x) ? Math.round(x * 1000) / 1000 : x);

function Pre({ v }: { v: unknown }) {
  return <pre className="whitespace-pre-wrap break-words rounded bg-slate-50 p-1 font-mono text-[11px]">{JSON.stringify(v, round3, 1)}</pre>;
}
