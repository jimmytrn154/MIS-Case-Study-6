import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import type { TurnaroundQuote } from "../../api/types";
import { Chip, Loading, RouteChoices } from "../../components/Bits";
import { SimulatedTag } from "../../components/Chrome";
import { humanize, money, pct } from "../../lib/format";
import { useCartProducts, useQuote, useRoute } from "../../lib/hooks";
import { useStore } from "../../store/useStore";

const REASON_TEXT: Record<string, string> = {
  ok: "Code applied.",
  no_code: "",
  one_code_per_order: "Only one code per order.",
  not_in_promo_table: "We don't recognise that code. A customer-service colleague can help.",
  retired_stacked_promo: "This code has been retired: it stacked extra discounts on sale prices.",
  bundle_requires_anchor_and_add_on: "BUNDLE10 needs at least one main item (anchor) and one add-on.",
  no_b_tier_items_in_bundle: "None of the items in this bundle are eligible for BUNDLE10.",
  requires_a_or_b_item: "SHIPFREE needs at least one eligible item in the cart.",
  requires_bopis_fulfilment: "PICKUP needs every item to be picked up in store.",
};

export function TurnaroundCart() {
  const { cart, code, preferred, setCode, setQty, removeFromCart, setPreferred, inspector, placeOrder } = useStore();
  const [draft, setDraft] = useState(code);
  useEffect(() => setDraft(code), [code]);
  const navigate = useNavigate();
  const products = useCartProducts(cart);
  const route = useRoute(cart, preferred);
  const sellableRoute = route.data?.lines.filter((l) => l.purchasable) ?? [];
  const fulfilment = sellableRoute.length && sellableRoute.every((l) => l.selected === "bopis") ? "bopis" : null;
  const quote = useQuote(cart, code, fulfilment);
  const q = quote.data as TurnaroundQuote | null;

  if (!cart.length) return <EmptyCart />;
  if (!products.data) return <Loading error={products.error} />;
  const ps = products.data;
  const roles = new Set(cart.filter((l) => ps[l.sku_id]?.purchasable).map((l) => ps[l.sku_id]?.bundle_role));
  const blocked = cart.filter((l) => ps[l.sku_id] && !ps[l.sku_id].purchasable);

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
      <section aria-label="Cart lines" className="space-y-3">
        <h1 className="text-xl font-bold text-slate-900">Cart</h1>
        <p className="text-xs text-slate-500">
          Bundle builder: {roles.has("anchor") ? "✓" : "○"} main item (anchor) · {roles.has("add_on") ? "✓" : "○"} add-on
          {roles.has("anchor") && roles.has("add_on") ? " — this cart qualifies as a bundle." : ""}
        </p>
        {cart.map((l) => {
          const p = ps[l.sku_id];
          if (!p) return null;
          const ld = q?.line_discounts.find((d) => d.sku_id === l.sku_id);
          const gm = q?.gm_check.find((g) => g.sku_id === l.sku_id);
          const rl = route.data?.lines.find((r) => r.sku_id === l.sku_id);
          return (
            <article key={l.sku_id} data-sku={l.sku_id} className="rounded-xl border border-slate-200 bg-white p-4">
              <div className="flex flex-wrap items-start gap-3">
                <div className="min-w-0 flex-1">
                  <Link to={`/product/${l.sku_id}`} data-pim-field="identity.product_name_clean" className="font-semibold text-slate-900 hover:underline">
                    {p.identity.product_name_clean}
                  </Link>
                  <div className="mt-1 flex flex-wrap gap-1">
                    <Chip data-pim-field="bundle_role">{humanize(p.bundle_role)}</Chip>
                    {inspector && <Chip tone="blue" data-pim-field="margin.margin_tier">{p.margin.margin_tier}</Chip>}
                  </div>
                </div>
                <div className="text-right text-sm">
                  {p.purchasable ? (
                    <>
                      <div data-pim-field="pricing.current_price_usd">{money(p.price)} each</div>
                      {ld && ld.discount > 0 && (
                        <div data-rule="rules.validate_code" data-inspect={JSON.stringify(ld)} className="font-medium text-emerald-700">
                          −{ld.discount_pct}% ({money(ld.unit_discount_usd)} off each)
                        </div>
                      )}
                      {ld && ld.discount === 0 && q?.code && (
                        <div data-rule="rules.validate_code" data-inspect={JSON.stringify(ld)} className="text-xs text-slate-500">no discount on this item</div>
                      )}
                      <div className="font-semibold">{money(ld?.line_total_usd ?? (p.price ?? 0) * l.qty)}</div>
                    </>
                  ) : (
                    <div data-rule="adapter.purchasable" className="text-amber-800">Price being verified — can't be ordered yet</div>
                  )}
                </div>
              </div>

              <div className="mt-2 flex items-center gap-2 text-sm">
                <label className="text-slate-500">Qty
                  <input type="number" min={1} max={20} value={l.qty} onChange={(e) => setQty(l.sku_id, Number(e.target.value))}
                         className="ml-1 w-14 rounded border border-slate-300 px-1" />
                </label>
                <button onClick={() => removeFromCart(l.sku_id)} className="text-xs text-rose-700 underline">Remove</button>
              </div>

              {inspector && gm && (
                <div data-rule="rules.gm_check" data-inspect={JSON.stringify(gm)}
                     className={`mt-2 rounded border px-2 py-1 font-mono text-[11px] ${gm.ok ? "border-emerald-300 bg-emerald-50" : "border-rose-300 bg-rose-50"}`}>
                  GM check ({gm.label}): {pct(gm.gm_current)} → {pct(gm.gm_after)} after {pct(gm.discount, 0)} · floor {pct(gm.gm_floor, 0)} ·{" "}
                  {gm.ok ? "rule held" : "BREACH"}{gm.below_floor_at_current_price ? " · already below floor at current price" : ""}
                </div>
              )}

              {rl && (
                <div className="mt-3 border-t border-slate-100 pt-3">
                  <RouteChoices line={rl} onChoose={(o) => setPreferred(l.sku_id, o)} />
                </div>
              )}
            </article>
          );
        })}
        {route.data?.consolidation.applied && (
          <p data-rule="rules.route" data-inspect={JSON.stringify(route.data.consolidation)} className="text-xs text-slate-600">
            Boxed items grouped at one store ({route.data.consolidation.store_id}) to avoid a split shipment. <SimulatedTag />
          </p>
        )}
      </section>

      <aside aria-label="Order summary" className="h-fit space-y-3 rounded-xl border border-slate-200 bg-white p-4">
        <form
          onSubmit={(e) => { e.preventDefault(); setCode(draft.trim()); }}
          className="flex gap-2"
        >
          <label className="sr-only" htmlFor="code">Promo code</label>
          <input id="code" value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Promo code"
                 className="min-w-0 flex-1 rounded-md border border-slate-300 px-2 py-1 text-sm uppercase" />
          <button className="rounded-md bg-slate-900 px-3 py-1 text-sm font-semibold text-white">Apply</button>
        </form>
        {q && q.code && (
          <p data-rule="rules.validate_code" data-inspect={JSON.stringify({ valid: q.valid, reason: q.reason, escalate: q.escalate })}
             className={`text-xs ${q.valid ? "text-emerald-700" : "text-rose-700"}`}>
            {REASON_TEXT[q.reason] ?? q.reason}
            {q.escalate && <> (handoff: <code>{q.escalate}</code>)</>}
          </p>
        )}
        <p className="text-[11px] text-slate-400">{q?.label}</p>
        {q ? (
          <dl className="space-y-1 text-sm">
            <div className="flex justify-between"><dt>Subtotal</dt><dd>{money(q.totals.subtotal_usd)}</dd></div>
            <div className="flex justify-between text-emerald-700"><dt>Discount</dt><dd>−{money(q.totals.discount_usd)}</dd></div>
            <div className="flex justify-between"><dt>Shipping</dt><dd>{q.shipping === "free_standard" ? "Free standard" : "Standard"}</dd></div>
            {q.points > 0 && <div className="flex justify-between"><dt>PICKUP points</dt><dd>{q.points} ({q.points_status})</dd></div>}
            <div className="flex justify-between border-t border-slate-100 pt-1 font-semibold"><dt>Total</dt><dd>{money(q.totals.total_usd)}</dd></div>
          </dl>
        ) : <Loading error={quote.error} />}
        {blocked.length > 0 && <p className="text-xs text-amber-800">Remove items that can't be bought yet to place the order.</p>}
        <button
          disabled={!q || blocked.length > 0}
          onClick={() => { if (q) { placeOrder({ mode: "turnaround", lines: cart, quote: q, route: route.data ?? null, reminder: null }); navigate("/order"); } }}
          className="w-full rounded-lg bg-emerald-700 py-2.5 font-semibold text-white disabled:cursor-not-allowed disabled:bg-slate-300"
        >
          Place demo order
        </button>
        <p className="text-[11px] text-slate-400">Demo only: nothing is charged or shipped. No delivery dates are shown.</p>
      </aside>
    </div>
  );
}

export function EmptyCart() {
  return (
    <div className="p-8 text-center text-sm text-slate-600">
      Your cart is empty. <Link to="/" className="text-sky-700 underline">Browse the catalog</Link>
    </div>
  );
}
