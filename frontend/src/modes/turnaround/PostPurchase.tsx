import { Link } from "react-router-dom";
import type { TurnaroundQuote } from "../../api/types";
import { SimulatedTag } from "../../components/Chrome";
import { money, OPTION_LABEL } from "../../lib/format";
import { useStore } from "../../store/useStore";

const REMINDERS = ["3 months", "6 months", "12 months"];

export function TurnaroundPostPurchase() {
  const { lastOrder, setReminder, products } = useStore();
  if (!lastOrder || lastOrder.mode !== "turnaround") {
    return <p className="p-8 text-sm text-slate-600">No demo order yet. <Link className="underline" to="/cart">Go to cart</Link></p>;
  }
  const q = lastOrder.quote as TurnaroundQuote;
  return (
    <div className="mx-auto max-w-2xl space-y-5">
      <h1 className="text-2xl font-bold text-slate-900">Thanks — demo order placed</h1>
      <p className="text-sm text-slate-500">Demo only: nothing is charged or shipped.</p>

      <section className="rounded-xl border border-slate-200 bg-white p-4">
        <h2 className="text-sm font-semibold">How you'll get each item</h2>
        <ul className="mt-2 divide-y divide-slate-100 text-sm">
          {lastOrder.lines.map((l) => {
            const rl = lastOrder.route?.lines.find((r) => r.sku_id === l.sku_id);
            const ld = q.line_discounts.find((d) => d.sku_id === l.sku_id);
            return (
              <li key={l.sku_id} data-sku={l.sku_id} className="flex justify-between gap-3 py-2">
                <span>{products[l.sku_id]?.identity.product_name_clean ?? l.sku_id} × {l.qty}</span>
                <span className="text-right" data-rule="rules.route">
                  {rl ? OPTION_LABEL[rl.selected] : ""}
                  {rl?.selected_store && <> · {rl.selected_store.label}<SimulatedTag /></>}
                  <span className="block font-medium">{money(ld?.line_total_usd)}</span>
                </span>
              </li>
            );
          })}
        </ul>
        <p className="mt-2 text-right font-semibold">Total {money(q.totals.total_usd)}</p>
        <p className="text-xs text-slate-500">We'll tell you when each item is ready. No delivery date is promised.</p>
      </section>

      {q.points > 0 && (
        <section data-rule="rules.validate_code" data-inspect={JSON.stringify({ code: q.code, points: q.points, points_status: q.points_status })}
                 className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm">
          <strong>PICKUP bonus:</strong> {q.points} loyalty points for picking up in store.
          <span className="ml-1 text-xs text-emerald-800">(value {q.points_status}, illustrative)</span>
        </section>
      )}

      <section className="rounded-xl border border-slate-200 bg-white p-4">
        <h2 className="text-sm font-semibold">Replenishment reminder</h2>
        <p className="text-xs text-slate-500">You choose when, if at all. We make no claim about how long a product lasts.</p>
        <div role="radiogroup" className="mt-2 flex gap-2">
          {REMINDERS.map((r) => (
            <button key={r} role="radio" aria-checked={lastOrder.reminder === r} onClick={() => setReminder(r)}
                    className={`rounded-full border px-3 py-1 text-sm ${lastOrder.reminder === r ? "border-slate-900 bg-slate-900 text-white" : "border-slate-300"}`}>
              Remind me in {r}
            </button>
          ))}
        </div>
        {lastOrder.reminder && <p className="mt-2 text-xs text-emerald-700">Reminder set for {lastOrder.reminder} (demo: stored in this browser only).</p>}
      </section>
    </div>
  );
}
