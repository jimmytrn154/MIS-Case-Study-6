// Annotate overlay content (CLAUDE.md §11.5): numbered callouts per scenario × mode, plus a "catalog" set, for the
// Section 4.2 screenshots. Words only: every value the callout points at is rendered by the app from the backend
// (constants.py, PIM, rules), never written here. `ref` is the Failing-mode friction (observed_failures.json) the
// callout shows or fixes; scenario 7 is the claim guard, not a friction.
import type { Mode } from "../api/types";

export type CalloutKind = "friction" | "fix" | "guard";

export interface Callout {
  sel: string;          // CSS selector; the first visible match is used
  text?: string;        // optional: only matches whose text contains this
  label: string;
  ref?: string;         // "F1".."F8" or "Claim guard"
}

export interface AnnotationSet { title: string; callouts: Callout[] }

export type SetId = `s${1 | 2 | 3 | 4 | 5 | 6 | 7 | 8}` | "catalog";

const HANDOFF = { sel: "button", text: "Ask a fit specialist" };

export const ANNOTATIONS: Record<SetId, Record<Mode, AnnotationSet>> = {
  s1: {
    failing: { title: "1 · Fit rescue — today", callouts: [
      { sel: '[data-pim-field="variants.colors"]', label: "No fit guidance and no size list: the shopper guesses a compression size", ref: "F3" },
      { sel: '[data-observed="F6"]', label: "Most colours hidden behind “Show More”", ref: "F6" },
    ] },
    turnaround: { title: "1 · Fit rescue — turnaround", callouts: [
      { sel: '[data-pim-field="fit_sizing.fit_class"]', label: "One merchandiser-approved fit class", ref: "F3" },
      { sel: '[data-pim-field="fit_sizing.fit_confidence"]', label: "Fit confidence and return risk from the rules engine" },
      { sel: '[data-pim-field="fit_sizing.return_risk_drivers"]', label: "Why the risk is high, from the PIM" },
      { ...HANDOFF, label: "High return risk → hand-off to a fit specialist" },
      { sel: '[data-rule="adapter.colours"]', label: "Full colour list from the PIM", ref: "F6" },
    ] },
  },
  s2: {
    failing: { title: "2 · Wide sizing — today", callouts: [
      { sel: '[data-observed="F1"]', label: "Every colour shows “(Out of Stock)”", ref: "F1" },
      { sel: 'section[aria-label="Colours"] h2', label: "No size list, no width option, no fit guidance", ref: "F3" },
      { sel: '[data-observed="F4"]', label: "“Not slip-resistant” only inside the collapsed customer Q&A", ref: "F4" },
    ] },
    turnaround: { title: "2 · Wide sizing — turnaround", callouts: [
      { sel: '[data-pim-field="fit_sizing.size_advice"]', label: "Size advice from the PIM: half size up", ref: "F3" },
      { sel: '[data-pim-field="fit_sizing.width_options"]', label: "Wide (D) listed as a structured option" },
      { ...HANDOFF, label: "High return risk → fit specialist before ordering" },
      { sel: '[data-pim-field="seo.faq[2]"]', label: "“Not slip-resistant” as a sourced FAQ, not buried in Q&A", ref: "F4" },
    ] },
  },
  s3: {
    failing: { title: "3 · Store rescue — today", callouts: [
      { sel: '[data-pim-field="variants.colors"]', label: "No machine-readable stock, no pickup option", ref: "F1" },
      { sel: '[data-observed="F7"]', label: "“Sale” tag with no sale price", ref: "F7" },
      { sel: '[data-observed="F6"]', label: "Colours hidden behind “Show More”", ref: "F6" },
    ] },
    turnaround: { title: "3 · Store rescue — turnaround", callouts: [
      { sel: '[data-rule="rules.stock_status"]', label: "Store availability from simulated stock, always labelled", ref: "F1" },
      { sel: '[data-rule="rules.route"]', label: "Pickup offered by the routing rule; never a delivery date", ref: "F1" },
      { sel: '[data-pim-field="pricing.current_price_usd"]', label: "Real price, no unbacked “Sale” tag", ref: "F7" },
      { sel: '[data-pim-field="seo.faq[1]"]', label: "Inseam as a sourced FAQ, not only in customer Q&A", ref: "F4" },
    ] },
  },
  s4: {
    failing: { title: "4 · Ship-from-store — today", callouts: [
      { sel: '[data-sku="UA-1384672"]', label: "No store stock, no pickup or ship-from-store choice", ref: "F1" },
      { sel: "dt", text: "Shipping", label: "One option: standard shipping from the warehouse", ref: "F1" },
    ] },
    turnaround: { title: "4 · Ship-from-store — turnaround", callouts: [
      { sel: '[data-rule="rules.route"]', label: "Ship-from-store from simulated store stock, chosen by the routing rule; no delivery date", ref: "F1" },
      { sel: "dt", text: "Shipping", label: "Totals from the rules engine's quote" },
      { sel: '[data-pim-field="bundle_role"]', label: "Bundle role from the feed (add-on)" },
    ] },
  },
  s5: {
    failing: { title: "5 · No stock anywhere — today", callouts: [
      { sel: '[data-observed="F1"]', label: "Every colour “(Out of Stock)”, with no alternative offered", ref: "F1" },
      { sel: '[data-observed="F3"]', label: "Fit described two ways on one page", ref: "F3" },
    ] },
    turnaround: { title: "5 · No stock anywhere — turnaround", callouts: [
      { sel: '[data-rule="rules.stock_status"]', label: "No store has stock (simulated): pickup is not offered", ref: "F1" },
      { sel: '[data-rule="rules.route"]', label: "Ship from the distribution centre instead; never a date", ref: "F1" },
      { sel: '[data-pim-field="fit_sizing.fit_class"]', label: "One fit class instead of two descriptions", ref: "F3" },
    ] },
  },
  s6: {
    failing: { title: "6 · Margin gate — today", callouts: [
      { sel: '[data-rule="legacy.warmup"]', label: "Extra code stacked on an already-reduced sale price", ref: "F7" },
      { sel: "dt", text: "Promo", label: "Discount applied with no margin check", ref: "F7" },
    ] },
    turnaround: { title: "6 · Margin gate — turnaround", callouts: [
      { sel: '[data-sku="UA-1384001"] [data-rule="rules.validate_code"]', label: "HeatGear: capped below the B-tier cap by the modeled-GM floor", ref: "F7" },
      { sel: '[data-sku="UA-1386424"] [data-rule="rules.validate_code"]', label: "Crossback: B-tier cap", ref: "F7" },
      { sel: '[data-sku="UA-1379757"] [data-rule="rules.validate_code"]', label: "Rival hoodie (C-tier): no discount", ref: "F7" },
      { sel: 'p[data-rule="rules.validate_code"]', label: "One code per order, from the promo table" },
    ] },
  },
  s7: {
    failing: { title: "7 · Claim guard — today", callouts: [
      { sel: '[data-rule="legacy.search"]', label: "Keyword search on names only: no activity filter, no assistant", ref: "Claim guard" },
    ] },
    turnaround: { title: "7 · Claim guard — turnaround", callouts: [
      { sel: 'aside[aria-label="Filters"] label', text: "activity", label: "Running filter: the Crossback (low support) is excluded", ref: "Claim guard" },
      { sel: '[data-pim-field="performance.water_protection"]', label: "Verified claim badge: water-resistant, not waterproof", ref: "Claim guard" },
      { sel: '[data-rule="gateway.post_checks"]', label: "Assistant answer passed the guardrail gateway, with its source", ref: "Claim guard" },
    ] },
  },
  s8: {
    failing: { title: "8 · Blocked product — today", callouts: [
      { sel: '[data-observed="F2"][data-pim-field="pricing.current_price_usd"]', label: "No price shown", ref: "F2" },
      { sel: 'button[data-observed="F2"]', label: "Add to Bag still works with no price", ref: "F2" },
    ] },
    turnaround: { title: "8 · Blocked product — turnaround", callouts: [
      { sel: '[data-rule="adapter.purchasable"]', label: "Price being verified — notify me; no add-to-cart", ref: "F2" },
      { sel: '[data-pim-field="governance.human_review_status"]', label: "Blocked pending data: sent to merchandising", ref: "F2" },
      { sel: '[data-pim-field="performance.water_protection"]', label: "Water-resistant, not waterproof" },
    ] },
  },
  catalog: {
    failing: { title: "Catalog — today", callouts: [
      { sel: '[data-observed="F8"]', label: "Duplicate HeatGear card, different style, no price", ref: "F8" },
      { sel: '[data-sku="UA-6003983"]', label: "HeatGear Rib: its page's fit field reads “High Support”, a sports-bra scale", ref: "F5" },
      { sel: '[data-sku="UA-1382620"]', label: "No colour information; product pages hide colours behind “Show More”", ref: "F6" },
      { sel: '[data-observed="F1"]', label: "No machine-readable stock on any page", ref: "F1" },
    ] },
    turnaround: { title: "Catalog — turnaround", callouts: [
      { sel: '[data-sku="UA-1384001"]', label: "One HeatGear Women's Leggings card, with its price", ref: "F8" },
      { sel: '[data-sku="UA-6003983"] [data-pim-field="fit_sizing.fit_class"]', label: "HeatGear Rib: structured fit class", ref: "F5" },
      { sel: '[data-sku="UA-1382620"] [data-rule="adapter.colours"]', label: "Full colour count from the PIM", ref: "F6" },
      { sel: 'aside[aria-label="Filters"] h2', label: "Parametric filters from structured data" },
    ] },
  },
};
