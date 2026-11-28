import { useState } from "react";
import { Link } from "react-router-dom";
import { Chip, Loading, Price, Reviews } from "../../components/Bits";
import { ProductImage } from "../../components/ProductImage";
import { humanize } from "../../lib/format";
import { useCatalog } from "../../lib/hooks";

const FILTERS = ["gender", "category", "activity", "climate", "fit_class", "water_protection"] as const;

export function TurnaroundCatalog() {
  const [filters, setFilters] = useState<Record<string, string>>({});
  const { data, error, loading } = useCatalog(filters);
  const set = (k: string, v: string) => setFilters((f) => ({ ...f, [k]: v }));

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
        <p className="text-[11px] text-slate-400">Natural-language search arrives in M6.</p>
      </aside>

      <section>
        {loading && !data ? <Loading /> : error ? <Loading error={error} /> : (
          <>
            <p className="mb-3 text-sm text-slate-500">{data!.items.length} products</p>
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
                      <Chip data-pim-field="variants.colors" data-rule="adapter.colours">
                        {p.variants.colors.length ? `${p.variants.colors.length} colours` : "Colours not published"}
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
