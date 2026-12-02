// Formatting only. No business numbers live in the frontend; values come from the backend.
export const money = (v: number | null | undefined) =>
  v == null ? "" : `$${v.toFixed(2)}`;

export const pct = (fraction: number, digits = 1) => `${(fraction * 100).toFixed(digits)}%`;

/** Display-only cleanup of PIM strings ("badges: …", "Q&A: …", "… (Q&A only)", "… per Q&A only"). Data is unchanged. */
export const displayClaim = (c: string) =>
  c.replace(/^\s*(badges|q&a)\s*:\s*/i, "").replace(/\s*(\(q&a only\)|per q&a only)\s*$/i, "");

/** "1 product" / "2 products" (pass the plural when it isn't singular + "s"). */
export const count = (n: number, singular: string, plural = `${singular}s`) => `${n} ${n === 1 ? singular : plural}`;

export const humanize = (s: string) => s.replace(/_/g, " ");

const TOKEN = /([^.[\]]+)|\[(\d+)\]/g;

/** Resolve "seo.faq[0]" / "fit_sizing.fit_class" on a product object. */
export function getPath(obj: unknown, path: string): unknown {
  let cur: unknown = obj;
  for (const m of path.matchAll(TOKEN)) {
    if (cur == null) return undefined;
    cur = m[2] !== undefined ? (cur as unknown[])[Number(m[2])] : (cur as Record<string, unknown>)[m[1]];
  }
  return cur;
}

export const OPTION_LABEL: Record<string, string> = {
  bopis: "Pick up in store (BOPIS)",
  ship_from_store: "Ship from store",
  dc_ship: "Ship from distribution centre",
  notify_me: "Notify me",
};
