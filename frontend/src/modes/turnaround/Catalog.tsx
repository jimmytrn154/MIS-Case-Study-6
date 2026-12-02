import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api/client";
import { replayNlQueries } from "../../api/mockClient";
import { REPLAY, ReplayMiss } from "../../api/replay";
import { Chip, Loading, Price, Reviews } from "../../components/Bits";
import { ProductImage } from "../../components/ProductImage";
import { count, humanize } from "../../lib/format";
import { useCatalog } from "../../lib/hooks";
import { useStore } from "../../store/useStore";

const FILTERS = ["gender", "category", "activity", "climate", "fit_class", "water_protection", "width"] as const;

export function TurnaroundCatalog() {
  const filters = useStore((s) => s.catalogFilters);
  const setFilters = useStore((s) => s.setCatalogFilters);
  const { data, error, loading } = useCatalog(filters);
  const set = (k: string, v: string) => setFilters({ ...filters, [k]: v });

  return (
    <div className="grid gap-6 md:grid-cols-[220px_1fr]">
      <aside aria-label="Filters" className="space-y-3">
        <h2 className="text-sm font-semibold text-slate-900">Filter</h2>
        {FILTERS.map((k) => (
          <label key={k} className="block text-xs font-medium text-slate-600">
            {humanize(k)}
            <select
              value={filters[k] ?? ""}
              onChange={(e) => set(k, e.target.value)}
              className="mt-1 block w-full rounded-md border border-slate-300 bg-white px-2 py-1 text-sm text-slate-900"
            >
              <option value="">Any</option>
              {(data?.facets?.[k] ?? []).map((v) => <option key={v} value={v}>{humanize(v)}</option>)}
            </select>
          </label>
        ))}
        <label className="block text-xs font-medium text-slate-600">
          Max price (USD)
          <input
            type="number" min={0} value={filters.max_price ?? ""} onChange={(e) => set("max_price", e.target.value)}
            className="mt-1 block w-full rounded-md border border-slate-300 px-2 py-1 text-sm"
          />
        </label>
        {Object.values(filters).some(Boolean) && (
          <button onClick={() => setFilters({})} className="text-xs font-medium text-sky-700 underline">Clear filters</button>
        )}
      </aside>

      <section>
        <NLSearch facets={data?.facets ?? {}} />
        {loading && !data ? <Loading /> : error ? <Loading error={error} /> : (
          <>
            <p className="mb-3 text-sm text-slate-500">{count(data!.items.length, "product")}</p>
            <ul className="grid grid-cols-2 gap-4 lg:grid-cols-3">
              {data!.items.map((p) => (
                <li key={p.sku_id} data-sku={p.sku_id}>
                  <Link to={`/product/${p.sku_id}`} className="block rounded-xl border border-slate-200 bg-white p-3 hover:shadow-md">
                    <ProductImage sku={p.sku_id} category={p.identity.category} />
                    <h3 data-pim-field="identity.product_name_clean" className="mt-2 text-sm font-semibold text-slate-900">
                      {p.identity.product_name_clean}
                    </h3>
                    <div className="mt-1"><Price p={p} /></div>
                    <div className="mt-1"><Reviews p={p} /></div>
                    <div className="mt-2 flex flex-wrap gap-1">
                      {p.offer?.status === "ok" && p.offer.bundle10_max_pct > 0 && (
                        <Chip tone="green" data-rule="rules.max_discount" data-inspect={JSON.stringify(p.offer)}>
                          Bundle offer: up to {p.offer.bundle10_max_pct}% (margin-safe)
                        </Chip>
                      )}
                      {!p.purchasable && <Chip tone="amber" data-rule="adapter.purchasable">Notify me</Chip>}
                      {p.performance.water_protection === "water_resistant" && (
                        <Chip tone="blue" data-pim-field="performance.water_protection">Water-resistant, not waterproof</Chip>
                      )}
                      <Chip data-pim-field="fit_sizing.fit_class">
                        {p.fit_sizing.fit_class === "one_size" ? "one size" : `${humanize(p.fit_sizing.fit_class)} fit`}
                      </Chip>
                      <Chip data-pim-field="variants.colors" data-rule="adapter.colours">
                        {p.variants.colors.length ? count(p.variants.colors.length, "colour") : "Colours not published"}
                      </Chip>
                    </div>
                  </Link>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>
    </div>
  );
}

/** NL search (§8): the AI only proposes filters; they appear as editable chips and the catalog filter runs them.
 *  Phrases the data can't express stay visible as "not in structured data" chips; nothing is invented. */
function NLSearch({ facets }: { facets: Record<string, string[]> }) {
  const { catalogFilters: filters, setCatalogFilters, nl, setNl, sessionId, status } = useStore();
  const [query, setQuery] = useState(nl.query);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function search(override?: string) {
    const q = (override ?? query).trim();
    if (override) setQuery(override);
    if (!q) return;
    setBusy(true);
    setError(null);
    try {
      const r = await api.nlSearch(q, sessionId);
      const next: Record<string, string> = {};
      r.filters.forEach((f) => { next[f.field] = f.value; });
      if (r.max_price) next.max_price = String(r.max_price.value);
      if (r.fallback === "keyword") next.q = q;
      setCatalogFilters(next);
      setNl({ query: q, unmapped: r.unmapped, notice: r.notice, turnId: r.turn_id, label: r.unmapped_label });
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const chips = Object.entries(filters).filter(([, v]) => v);
  const editChip = (k: string, v: string) => setCatalogFilters({ ...filters, [k]: v });
  const removeChip = (k: string) => { const { [k]: _gone, ...rest } = filters; setCatalogFilters(rest); };

  return (
    <div className="mb-4 space-y-2">
      <form onSubmit={(e) => { e.preventDefault(); search(); }} className="flex gap-2" role="search">
        <label htmlFor="nl-search" className="sr-only">Describe what you're looking for</label>
        <input id="nl-search" value={query} onChange={(e) => setQuery(e.target.value)} maxLength={300}
               placeholder="Describe it, e.g. men's running shorts with a phone pocket"
               className="min-w-0 flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm" />
        <button disabled={busy || !query.trim()} className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-semibold text-white disabled:bg-slate-300">
          {busy ? "Searching…" : "Search"}
        </button>
      </form>
      {status?.killswitch && <p className="text-xs text-rose-700">AI search is paused; searches use keyword matching.</p>}
      {error && <p className="text-xs text-rose-700">{error === new ReplayMiss("").message
        ? "Replay mode: this search wasn't recorded. Pick a recorded search below." : "Search failed. Please try again."}</p>}
      {REPLAY && replayNlQueries().length > 0 && (
        <p className="flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500" data-rule="replay.nl_queries">
          Recorded searches:
          {replayNlQueries().map((q) => (
            <button key={q} type="button" onClick={() => search(q)}
                    className="rounded-full border border-indigo-200 bg-indigo-50 px-2 py-0.5 text-indigo-800">{q}</button>
          ))}
        </p>
      )}
      {(chips.length > 0 || nl.unmapped.length > 0) && (
        <div className="flex flex-wrap items-center gap-1.5" aria-label="Search filters">
          {chips.map(([k, v]) => (
            <span key={k} data-rule="nl_search" data-inspect={nl.turnId ? JSON.stringify({ turn_id: nl.turnId }) : undefined}
                  className="inline-flex items-center gap-1 rounded-full border border-sky-300 bg-sky-50 py-0.5 pl-2 pr-1 text-xs text-sky-900">
              <span className="font-medium">{k === "q" ? "keyword" : humanize(k)}:</span>
              {facets[k] ? (
                <select aria-label={`Edit ${humanize(k)}`} value={v} onChange={(e) => editChip(k, e.target.value)}
                        className="rounded border-0 bg-transparent py-0 pl-0 pr-5 text-xs">
                  {facets[k].map((o) => <option key={o} value={o}>{humanize(o)}</option>)}
                </select>
              ) : k === "max_price" ? (
                <input aria-label="Edit max price" type="number" min={0} value={v} onChange={(e) => editChip(k, e.target.value)}
                       className="w-16 rounded border-0 bg-transparent p-0 text-xs" />
              ) : <span>{v}</span>}
              <button onClick={() => removeChip(k)} aria-label={`Remove ${humanize(k)}`} className="rounded-full px-1 hover:bg-sky-200">✕</button>
            </span>
          ))}
          {nl.unmapped.map((u) => (
            <span key={u.phrase} title={u.reason}
                  className="inline-flex items-center gap-1 rounded-full border border-dashed border-slate-400 bg-slate-100 py-0.5 pl-2 pr-1 text-xs text-slate-600">
              “{u.phrase}” — {u.label ?? nl.label}
              <button onClick={() => setNl({ unmapped: nl.unmapped.filter((x) => x.phrase !== u.phrase) })}
                      aria-label={`Dismiss ${u.phrase}`} className="rounded-full px-1 hover:bg-slate-200">✕</button>
            </span>
          ))}
        </div>
      )}
      {nl.notice && <p className="text-xs text-amber-800">{nl.notice}</p>}
    </div>
  );
}
