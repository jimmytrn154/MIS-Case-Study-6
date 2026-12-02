import type { Product, RouteLine, StoreRow } from "../api/types";
import { humanize, money, OPTION_LABEL } from "../lib/format";
import { SimulatedTag } from "./Chrome";

/** Indeterminate spinner (static ring with reduced motion). */
export function Spinner({ className = "h-5 w-5" }: { className?: string }) {
  return (
    <span aria-hidden="true"
          className={`inline-block shrink-0 rounded-full border-2 border-slate-300 border-t-slate-900 motion-safe:animate-spin ${className}`} />
  );
}

/** A light band sweeping across its positioned parent (index.css .tryon-shimmer; still with reduced motion). */
export function Shimmer() {
  return (
    <span aria-hidden="true" className="pointer-events-none absolute inset-0 overflow-hidden">
      <span className="tryon-shimmer absolute inset-0 block" />
    </span>
  );
}

export function Loading({ error }: { error?: string | null }) {
  return <p className="p-8 text-sm text-slate-500">{error ? `Could not load: ${error}` : "Loading…"}</p>;
}

export function Chip({ children, tone = "slate", ...rest }: React.HTMLAttributes<HTMLSpanElement> & { tone?: string }) {
  const tones: Record<string, string> = {
    slate: "border-slate-200 bg-slate-50 text-slate-700",
    green: "border-emerald-200 bg-emerald-50 text-emerald-800",
    amber: "border-amber-200 bg-amber-50 text-amber-900",
    red: "border-rose-200 bg-rose-50 text-rose-800",
    blue: "border-sky-200 bg-sky-50 text-sky-800",
  };
  return <span {...rest} className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium ${tones[tone]}`}>{children}</span>;
}

/** Turnaround price block. OutRun has no price: never invent one. */
export function Price({ p, large = false }: { p: Product; large?: boolean }) {
  if (p.price == null) {
    return (
      <span data-pim-field="pricing.current_price_usd" data-rule="adapter.purchasable" className="text-sm font-medium text-amber-800">
        Price being verified
      </span>
    );
  }
  const marked = p.pricing.list_price_usd != null && p.price < p.pricing.list_price_usd;
  return (
    <span className={large ? "text-2xl" : "text-base"}>
      <span data-pim-field="pricing.current_price_usd" className="font-semibold text-slate-900">{money(p.price)}</span>
      {marked && (
        <>
          <s data-pim-field="pricing.list_price_usd" className="ml-2 text-sm text-slate-400">{money(p.pricing.list_price_usd)}</s>
          <span data-pim-field="pricing.markdown_pct" className="ml-2 text-xs font-medium text-rose-700">−{p.pricing.markdown_pct}%</span>
        </>
      )}
    </span>
  );
}

export function Reviews({ p }: { p: Product }) {
  const n = p.social_proof.review_count;
  if (!n) return <span data-pim-field="social_proof.review_count" className="text-xs text-slate-500">No reviews yet</span>;
  return (
    <span data-pim-field="social_proof.rating" className="text-xs text-slate-600">
      ★ {p.social_proof.rating?.toFixed(1)} <span className="text-slate-400">({n.toLocaleString()} reviews)</span>
    </span>
  );
}

const STATUS_TONE: Record<string, string> = { available: "text-emerald-700", limited: "text-amber-700", none: "text-slate-400" };

export function StoreStatus({ row }: { row: StoreRow }) {
  return (
    <li data-rule="rules.stock_status" data-inspect={JSON.stringify(row)} className="flex items-center justify-between gap-2 py-1 text-sm">
      <span>{row.label}</span>
      <span className={`whitespace-nowrap font-medium ${STATUS_TONE[row.status ?? "none"]}`}>
        {row.status === "limited" ? row.message : row.status === "available" ? `${row.units} units` : "none"}
        <SimulatedTag />
      </span>
    </li>
  );
}

/** One cart/product line's fulfilment options from rules.route. Shopper chooses; never a delivery date.
 *  The engine's notes (e.g. why a 1-unit store isn't offered) go to the Inspector, not the shopper. */
export function RouteChoices({ line, onChoose }: { line: RouteLine; onChoose: (option: string) => void }) {
  const noStore = !line.offered.some((o) => o === "bopis" || o === "ship_from_store");
  const onlyLimited = line.store_stock.some((r) => r.status === "limited");
  return (
    <div data-rule="rules.route" data-inspect={JSON.stringify({ offered: line.offered, selected: line.selected, selection: line.selection, notes: line.notes })}>
      <fieldset className="space-y-1">
        <legend className="sr-only">Fulfilment for {line.sku_id}</legend>
        {line.options.map((o) => {
          const store = line.selected === o.type ? line.selected_store : o.stores?.[0] ?? null;
          return (
            <label key={o.type} className="flex cursor-pointer items-start gap-2 text-sm">
              <input
                type="radio"
                name={`ful-${line.sku_id}`}
                checked={line.selected === o.type}
                onChange={() => onChoose(o.type)}
                className="mt-1"
              />
              <span>
                <span className="font-medium">{OPTION_LABEL[o.type] ?? humanize(o.type)}</span>
                {store && (
                  <span className="text-slate-600"> · {store.label} ({store.units} units<SimulatedTag />)</span>
                )}
                {o.note && <span className="block text-xs text-slate-500">{o.note}</span>}
              </span>
            </label>
          );
        })}
      </fieldset>
      {noStore && line.purchasable && (
        <p className="mt-1 text-xs text-slate-500">
          {onlyLimited ? "No store has enough stock for pickup" : "No store has stock"} <SimulatedTag />
        </p>
      )}
    </div>
  );
}
