// Failing mode (CLAUDE.md §11.2): rebuilds only what Section 1.3 observed. Each friction element carries
// data-observed="F#" so the Inspector shows the observation and its source quote.
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import type { FailingQuote, Product } from "../../api/types";
import { Loading } from "../../components/Bits";
import { ProductImage } from "../../components/ProductImage";
import { displayClaim, money, pct } from "../../lib/format";
import { useCartProducts, useCatalog, useQuote } from "../../lib/hooks";
import { useStore } from "../../store/useStore";
import { EmptyCart } from "../turnaround/Cart";

function FailingPrice({ p }: { p: Product }) {
  const r = p.failing?.render ?? {};
  if (r.price_blank) {
    // F2: the live page rendered no price at all
    return <span data-observed="F2" data-pim-field="pricing.current_price_usd" className="inline-block min-h-5 min-w-16" aria-label="no price shown" />;
  }
  const marked = p.pricing.list_price_usd != null && p.price != null && p.price < p.pricing.list_price_usd;
  return (
    <span>
      <span data-pim-field="pricing.current_price_usd" className={marked ? "font-bold text-red-700" : "font-bold"}>{money(p.price)}</span>
      {marked && <s className="ml-2 text-sm text-stone-500">{money(p.pricing.list_price_usd)}</s>}
    </span>
  );
}

function SaleTag({ p }: { p: Product }) {
  if (!p.failing?.render.sale_tag_no_price) return null;
  const pending = p.failing.frictions.find((f) => f.id === "F7")?.pending_confirmation;
  return (
    <span data-observed="F7" data-pim-field="margin.sale_tag_no_price"
          className="ml-2 rounded-sm bg-red-600 px-1.5 py-0.5 text-[11px] font-bold uppercase text-white"
          title={pending ? "Attribution pending Member 1 confirmation" : undefined}>
      Sale
    </span>
  );
}

export function FailingCatalog() {
  const [q, setQ] = useState("");
  const [submitted, setSubmitted] = useState("");
  const { data, error, loading } = useCatalog(submitted ? { q: submitted } : {});
  return (
    <div>
      <form onSubmit={(e) => { e.preventDefault(); setSubmitted(q.trim()); }} className="mb-4 flex max-w-md gap-2" data-rule="legacy.search">
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search"
               className="min-w-0 flex-1 border border-stone-400 bg-white px-2 py-1 text-sm" aria-label="Keyword search" />
        <button className="border border-stone-500 bg-stone-200 px-3 py-1 text-sm">Search</button>
      </form>
      {data?.catalog_notes?.map((n) => (
        <p key={n.id} data-observed={n.friction_id} className="mb-4 border-l-4 border-rose-400 bg-rose-50 px-3 py-1.5 text-xs text-rose-900">
          {n.text} <span className="text-rose-700">({n.sources[0].doc})</span>
        </p>
      ))}
      {loading && !data ? <Loading /> : error ? <Loading error={error} /> : (
        <ul className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          {data!.items.map((p) => (
            <li key={p.sku_id} data-sku={p.sku_id}>
              <Link to={`/product/${p.sku_id}`} className="block border border-stone-300 bg-white p-2 hover:border-stone-500">
                <ProductImage sku={p.sku_id} category={p.identity.category} className="rounded-none" />
                <h3 className="mt-2 text-sm text-stone-900">{p.identity.product_name_clean}</h3>
                <div className="mt-1 text-sm"><FailingPrice p={p} /><SaleTag p={p} /></div>
              </Link>
            </li>
          ))}
          {data!.duplicate_cards?.map((d) => (
            // F8: duplicate HeatGear card (style 1383559, no price), as seen on the live site
            <li key={d.card_id} data-observed="F8" data-inspect={JSON.stringify(d)}>
              <div className="block border border-stone-300 bg-white p-2">
                <ProductImage sku={`UA-${d.style_id}`} category="bottoms" className="rounded-none" />
                <h3 className="mt-2 text-sm text-stone-900">{d.name}</h3>
                <div className="mt-1 min-h-5 text-sm" aria-label="no price shown" />
                <p className="text-[10px] text-stone-400">style {d.style_id} · {d.label}</p>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Colours({ p }: { p: Product }) {
  // B5: the colour names the live page rendered (PIM variants.colors), then "Show More (+N)" where the PIM
  // states a hidden count. Never an empty colour row.
  const r = p.failing?.render ?? {};
  const [expanded, setExpanded] = useState(false);
  if (!p.variants.colors.length) return null;
  const oos = r.out_of_stock_all_colours;
  const hidden = r.hidden_colour_count;
  return (
    <section aria-label="Colours" data-pim-field="variants.colors">
      <h2 className="text-sm font-semibold text-stone-800">Color</h2>
      <ul className="mt-1 space-y-0.5 text-sm">
        {p.variants.colors.map((c) => (
          <li key={c.code} data-observed={oos ? "F1" : c.name == null ? "F6" : undefined}>
            {/* F6: unnamed codes are shown raw; F1: "(Out of Stock)" only where Section 3.3 names the SKU */}
            {c.name ?? c.code}{oos && <span className="text-stone-500"> (Out of Stock)</span>}
          </li>
        ))}
      </ul>
      {r.colours_behind_show_more && (
        <div data-observed="F6" className="mt-1 text-sm">
          <button onClick={() => setExpanded(true)} className="text-blue-700 underline">
            Show More{hidden ? ` (+${hidden})` : ""}
          </button>
          {expanded && (
            <p className="mt-1 text-xs text-stone-500">
              The live page hid {hidden ? `${hidden} more colours` : "more colours"} here; their names were not captured.
            </p>
          )}
        </div>
      )}
    </section>
  );
}

function Features({ p }: { p: Product }) {
  const c = p.failing?.content;
  if (!c || (!c.feature_bullets.length && !c.composition)) return null;
  return (
    <section aria-label="Features" className="text-sm text-stone-800">
      <h2 className="font-semibold">Features</h2>
      <ul className="mt-1 list-disc space-y-0.5 pl-5">
        {c.feature_bullets.map((b) => <li key={b.pim_field} data-pim-field={b.pim_field}>{displayClaim(b.value)}</li>)}
      </ul>
      {c.composition && <p className="mt-2" data-pim-field={c.composition.pim_field}>{c.composition.value}</p>}
    </section>
  );
}

function QaBlock({ p }: { p: Product }) {
  // Collapsed customer Q&A. F4: facts like inseam, weight, "no UPF", "not slip-resistant" lived only here.
  const c = p.failing?.content;
  if (!c?.qa.length) return null;
  const qaOnly = new Set((p.failing?.render.qa_only ?? []).map((x) => x.pim_field));
  return (
    <details data-observed={qaOnly.size ? "F4" : undefined} className="border border-stone-300 bg-white p-2 text-sm">
      <summary className="cursor-pointer font-semibold text-stone-800">Customer Questions &amp; Answers ({c.qa.length})</summary>
      <ul className="mt-2 space-y-2">
        {c.qa.map((x) => (
          <li key={x.pim_field} data-pim-field={x.pim_field} data-observed={qaOnly.has(x.pim_field) ? "F4" : undefined}
              data-inspect={x.generated_by ? JSON.stringify({ answer_text: x.generated_by }) : undefined}>
            {x.q && <p className="font-medium">Q: {x.q}</p>}
            <p>A: {displayClaim(x.a)}</p>
          </li>
        ))}
      </ul>
    </details>
  );
}

export function FailingProduct({ p }: { p: Product }) {
  const addToCart = useStore((s) => s.addToCart);
  const r = p.failing?.render ?? {};
  return (
    <article data-sku={p.sku_id} className="grid gap-6 md:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
      <ProductImage sku={p.sku_id} category={p.identity.category} className="rounded-none" />
      <div className="space-y-4">
        <h1 className="text-2xl text-stone-900">{p.identity.product_name_clean}</h1>
        <div className="text-lg"><FailingPrice p={p} /><SaleTag p={p} /></div>
        {r.fit_copy && (
          <div data-observed="F3" className="space-y-0.5 text-sm text-stone-700">
            {r.fit_copy.map((t) => <p key={t}>{t}</p>)}
          </div>
        )}
        {r.fit_field && <p data-observed="F5" className="text-sm text-stone-700">Fit: {r.fit_field}</p>}
        <Colours p={p} />
        {/* No size list: no live page rendered one (Section 1.3). */}
        <button
          onClick={() => addToCart(p.sku_id)}
          data-observed={r.add_to_cart_enabled ? "F2" : undefined}
          className="w-full bg-stone-800 py-3 font-semibold uppercase tracking-wide text-white hover:bg-stone-700"
        >
          Add to Bag
        </button>
        <Features p={p} />
        <QaBlock p={p} />
      </div>
    </article>
  );
}

export function FailingCart() {
  const { cart, code, setCode, setQty, removeFromCart, inspector, placeOrder } = useStore();
  const [draft, setDraft] = useState(code);
  useEffect(() => setDraft(code), [code]);
  const navigate = useNavigate();
  const products = useCartProducts(cart);
  const quote = useQuote(cart, code, null);
  const q = quote.data as FailingQuote | null;

  if (!cart.length) return <EmptyCart />;
  if (!products.data) return <Loading error={products.error} />;
  const ps = products.data;

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_320px]">
      <section className="space-y-2">
        <h1 className="text-xl text-stone-900">Shopping Bag</h1>
        {cart.map((l) => {
          const p = ps[l.sku_id];
          const ql = q?.lines.find((x) => x.sku_id === l.sku_id);
          const leak = q?.legacy_leak.find((x) => x.sku_id === l.sku_id);
          if (!p) return null;
          return (
            <article key={l.sku_id} data-sku={l.sku_id} className="border border-stone-300 bg-white p-3">
              <div className="flex justify-between gap-3">
                <span className="text-stone-900">{p.identity.product_name_clean}</span>
                {/* C12: stacked column with spacing so the WARMUP label never overlaps the struck price */}
                <div className="flex flex-col items-end gap-1.5 text-right text-sm">
                  {ql?.unit_price == null ? (
                    <span data-observed="F2" className="text-stone-500">{ql?.price_label ?? "Price unavailable"}</span>
                  ) : ql.extra_pct > 0 ? (
                    <s className="text-stone-500">{money(ql.unit_price)}</s>
                  ) : (
                    <span>{money(ql.unit_price)}</span>
                  )}
                  {ql && ql.extra_pct > 0 && (
                    <span data-observed="F7" data-rule="legacy.warmup"
                          className="whitespace-nowrap rounded-sm bg-red-50 px-1.5 py-0.5 text-xs font-bold text-red-700">
                      {q?.code}: extra {pct(ql.extra_pct, 0)} off sale price
                    </span>
                  )}
                  <span className="font-semibold">{money(ql?.line_total_usd)}</span>
                </div>
              </div>
              <div className="mt-1 flex items-center gap-2 text-xs">
                <label>Qty <input type="number" min={1} max={20} value={l.qty} onChange={(e) => setQty(l.sku_id, Number(e.target.value))} className="w-12 border border-stone-300 px-1" /></label>
                <button onClick={() => removeFromCart(l.sku_id)} className="underline">Remove</button>
              </div>
              {inspector && leak && (
                <div data-observed="F7" data-rule="legacy.warmup" data-inspect={JSON.stringify(leak)}
                     className="mt-2 rounded border border-rose-300 bg-rose-50 px-2 py-1 font-mono text-[11px] text-rose-900">
                  Margin leak ({leak.label} GM): {pct(leak.gm_current)} → {pct(leak.gm_after)} · list {money(leak.list_price)} → sale {money(leak.sale_price)} → {money(leak.final_unit_price)} · floor {pct(leak.gm_floor, 0)} {leak.below_floor ? "BREACHED" : ""}
                </div>
              )}
            </article>
          );
        })}
      </section>
      <aside className="h-fit space-y-2 border border-stone-300 bg-white p-3">
        <form onSubmit={(e) => { e.preventDefault(); setCode(draft.trim()); }} className="flex gap-2">
          <input value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Promo code" aria-label="Promo code"
                 className="min-w-0 flex-1 border border-stone-400 px-2 py-1 text-sm uppercase" />
          <button className="border border-stone-500 bg-stone-200 px-3 text-sm">Apply</button>
        </form>
        {q?.status === "invalid_code" && <p className="text-xs text-red-700">Invalid code.</p>}
        {q?.status === "applied" && <p className="text-xs text-green-700">Code {q.code} applied.</p>}
        {q ? (
          <dl className="space-y-1 text-sm">
            <div className="flex justify-between"><dt>Subtotal</dt><dd>{money(q.totals.subtotal_usd)}</dd></div>
            <div className="flex justify-between"><dt>Promo</dt><dd>−{money(q.totals.discount_usd)}</dd></div>
            <div className="flex justify-between"><dt>Shipping</dt><dd>Standard</dd></div>
            <div className="flex justify-between font-bold"><dt>Total</dt><dd>{money(q.totals.total_usd)}</dd></div>
          </dl>
        ) : <Loading error={quote.error} />}
        <button disabled={!q}
                onClick={() => { if (q) { placeOrder({ mode: "failing", lines: cart, quote: q, route: null, reminder: null }); navigate("/order"); } }}
                className="w-full bg-stone-800 py-2 font-semibold uppercase text-white disabled:bg-stone-300">
          Checkout
        </button>
      </aside>
    </div>
  );
}

export function FailingPostPurchase() {
  const { lastOrder, products } = useStore();
  if (!lastOrder || lastOrder.mode !== "failing") {
    return <p className="p-8 text-sm">No order yet. <Link className="underline" to="/cart">Go to bag</Link></p>;
  }
  const q = lastOrder.quote as FailingQuote;
  return (
    <div className="mx-auto max-w-xl space-y-3 border border-stone-300 bg-white p-4">
      <h1 className="text-xl">Thank you for your order</h1>
      <ul className="text-sm">
        {q.lines.map((l) => (
          <li key={l.sku_id} className="flex justify-between">
            <span>{products[l.sku_id]?.identity.product_name_clean ?? l.sku_id} × {l.qty}</span>
            <span>{money(l.line_total_usd)}</span>
          </li>
        ))}
      </ul>
      <p className="font-bold">Total {money(q.totals.total_usd)}</p>
      <p className="text-xs text-stone-500">Demo only: nothing is charged or shipped.</p>
    </div>
  );
}
