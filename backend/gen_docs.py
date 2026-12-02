"""Generate docs/business_rules.md from constants.py + live rules output (CLAUDE.md §4.7).

Run from repo root:  python -m backend.gen_docs
Output is deterministic (no timestamps) so a test can detect drift between code and doc.
"""
from __future__ import annotations

import sys
from pathlib import Path

from backend import adapter, rules
from backend import constants as C
from backend.config import DOCS_DIR

OUT_PATH = DOCS_DIR / "business_rules.md"


def _pct(x: float, nd: int = 1) -> str:
    return f"{x * 100:.{nd}f}%"


def _table(headers: list[str], rows: list[list]) -> str:
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def render() -> str:
    cat = adapter.get_catalog()
    name = {s: p["identity"]["product_name_clean"] for s, p in cat.items()}
    L: list[str] = []
    a = L.append

    a("# Business rules (report Section 4.3)")
    a("")
    a("> **Generated file. Do not edit by hand.** Source: `backend/constants.py` + `backend/rules.py`. "
      "Regenerate with `python -m backend.gen_docs`; `test_docs.py` fails if this file drifts from the code.")
    a(">")
    a("> Academic prototype, not affiliated with Under Armour. Store stock is **simulated** (seed 42). "
      "Prices are a 16 Nov 2026 snapshot. Promo codes are **illustrative**. GM figures are **modeled**: "
      "unit cost is not public, so they follow Member 1's assumption that list price earns the FY26 GM.")
    a("")
    a("**Principle:** the AI talks and proposes; deterministic code decides anything involving money, stock or liability.")
    a("")

    # --- Intervention matrix --------------------------------------------------
    a("## 1. Which lever each rule addresses (report 2.1)")
    a("")
    a(_table(["Lever", "Rule", "Code"], [[r["lever"], r["rules"], f"`{r['code']}`"] for r in C.LEVER_MAP]))
    a("")

    # --- Constants ------------------------------------------------------------
    a("## 2. Constants")
    a("")
    a(_table(["Constant", "Value", "Meaning"], [
        ["`GM_FLOOR`", _pct(C.GM_FLOOR, 0), "Modeled GM may never go below this after any discount"],
        ["`B_TIER_MAX_DISCOUNT`", _pct(C.B_TIER_MAX_DISCOUNT, 0), "Hard cap on any extra discount for B_watch items"],
        ["`SAFETY_STOCK`", f"{C.SAFETY_STOCK} units", "A store is 'available' only at ≥ this; 1 unit = 'limited, check with store'"],
        ["`FIT_HANDOFF_TIER`", f"`{C.FIT_HANDOFF_TIER}`",
         f"Fit-specialist handoff iff return_risk_tier is this (≈ fit_confidence ≤ {C.FIT_HANDOFF_CONFIDENCE_EQUIV:.2f}, "
         f"score ≥ {C.FIT_HANDOFF_SCORE_EQUIV})"],
        ["`FIT_CONFIDENCE_DIVISOR`", C.FIT_CONFIDENCE_DIVISOR, "fit_confidence = round(1 − size_risk_score / 250, 2)"],
        ["`PICKUP_POINTS`", f"{C.PICKUP_POINTS} ({C.PICKUP_POINTS_STATUS})", "PICKUP loyalty bonus; value TBD by Member 3"],
    ]))
    a("")

    # --- Discounts ------------------------------------------------------------
    a("## 3. Maximum discount by margin tier")
    a("")
    a("Modeled GM after an extra discount *d* on the current price:")
    a("")
    a("```")
    a("gm_after = 1 − (1 − gm_current) / (1 − d)")
    a("```")
    a("")
    a(_table(["Tier", "Max extra discount", "Rule"], [
        [f"`{C.TIER_A}`", "0%", "Protect full price"],
        [f"`{C.TIER_B}`", f"min({_pct(C.B_TIER_MAX_DISCOUNT, 0)}, 1 − (1 − gm_current) / (1 − {C.GM_FLOOR})), floored to a whole percent",
         "Capped by the GM floor"],
        [f"`{C.TIER_C}`", "0%", "Already eroded (markdown > 20% or a stacked code); no further discount"],
        [f"`{C.TIER_UNVERIFIED}`", "n/a (blocked)", "Not sellable until the price is verified"],
    ]))
    a("")
    a("### 3.1 Expected values (asserted by tests)")
    a("")
    rows = []
    for e in C.EXPECTED_MAX_DISCOUNT:
        m = rules.max_discount(e["sku_id"], cat)
        rows.append([e["sku_id"], e["product"], f"{e['gm_current_pct']}%",
                     f"**{m['max_discount_pct']}%**", _pct(m["gm_after"])])
    a(_table(["SKU", "Product", "gm_current", "max_discount", "gm_after (modeled)"], rows))
    a("")
    hg = rules.max_discount("UA-1384001", cat)
    hg_next = rules.gm_after(hg["gm_current"], (hg["max_discount_pct"] + 1) / 100)
    a(f"{name['UA-1384001']} is capped at **{hg['max_discount_pct']}%** because "
      f"{hg['max_discount_pct'] + 1}% would take modeled GM to {_pct(hg_next, 2)}, below {_pct(C.GM_FLOOR, 0)}.")
    a("")
    a("### 3.2 All 15 SKUs")
    a("")
    rows = []
    for s in cat:
        m = rules.max_discount(s, cat)
        gm = "n/a" if m["gm_current"] is None else _pct(m["gm_current"])
        after = "n/a" if m["gm_after"] is None else _pct(m["gm_after"])
        status = "blocked" if m["status"] == "blocked" else f"{m['max_discount_pct']}%"
        rows.append([s, name[s], f"`{m['tier']}`", gm, status, after])
    a(_table(["SKU", "Product", "Tier", "gm_current", "max_discount", "gm_after"], rows))
    a("")
    a(f"Property test: for all {C.EXPECTED_PRICED_COUNT} priced SKUs and every discount the engine allows, "
      f"gm_after ≥ {_pct(C.GM_FLOOR, 0)}. Some C-tier items already sit below the floor at their current price; "
      "they get 0%, so the engine never makes that worse.")
    a("")

    # --- Promo table ----------------------------------------------------------
    a("## 4. Promo table (illustrative codes, not real UA codes)")
    a("")
    a(_table(["Code", "Effect", "Eligibility", "Notes"],
             [[f"`{k}`", v["effect"], v["eligibility"], v.get("note", v.get("reason", ""))] for k, v in C.PROMO_TABLE.items()]))
    a("")
    a("Global rules:")
    a("")
    a(f"- **One code per order.** More than one code returns `{C.MULTI_CODE_REASON}` and no discount.")
    a("- **No price-reducing code on C-tier** (or `UNVERIFIED`) items. UNVERIFIED lines (OutRun) are `blocked` at 0% and excluded from totals.")
    a(f"- PICKUP is awarded **once per order** when at least one line is picked up in store (BOPIS), including an all-C-tier cart: {C.PICKUP_POINTS} loyalty points ({C.PICKUP_POINTS_STATUS}); it never changes a price.")
    a("- No code stacks on an item already below list price, except that BUNDLE10 may apply to a B item while still respecting the GM floor.")
    a(f"- An unknown code returns `valid: false`, reason `{C.UNKNOWN_CODE_RESULT['reason']}`, "
      f"and escalates to `{C.UNKNOWN_CODE_RESULT['escalate']}`.")
    a("- BUNDLE10 counts only sellable lines when it checks for an anchor plus an add-on.")
    a("")
    a("### 4.1 Worked example (scenario 6: margin gate)")
    a("")
    ex = rules.validate_code("BUNDLE10", {"lines": [{"sku_id": s, "qty": 1} for s in
                                                    ("UA-1384001", "UA-1386424", "UA-1379757")]}, cat)
    rows = []
    for ld, g in zip(ex["line_discounts"], ex["gm_check"]):
        p = cat[ld["sku_id"]]
        rows.append([ld["sku_id"], name[ld["sku_id"]], p["bundle_role"], f"`{p['margin']['margin_tier']}`",
                     f"{ld['discount_pct']}%", _pct(g["gm_after"]), "✓" if g["ok"] else "✗"])
    a(_table(["SKU", "Product", "Bundle role", "Tier", "BUNDLE10", "gm_after", "Floor rule held"], rows))
    a("")
    rival = next(g for g in ex["gm_check"] if g["sku_id"] == "UA-1379757")
    a(f"{name['UA-1379757']} is C-tier and gets 0%. Its modeled GM ({_pct(rival['gm_current'])}) is already below "
      "the floor at the current price; the engine does not discount it further (`below_floor_at_current_price: true`). "
      "'Floor rule held' means no engine discount pushed GM under the floor.")
    a("")

    # --- Fit ------------------------------------------------------------------
    a("## 5. Fit advice and handoff")
    a("")
    a(f"- `handoff = true` iff `return_risk_tier == \"{C.FIT_HANDOFF_TIER}\"` and routes to `{C.FIT_HANDOFF_QUEUE}`.")
    a(f"- When `fit_conflict` is true: “{C.FIT_CONFLICT_MESSAGE}”")
    a(f"- No size grid is ever shown: “{C.SIZE_LIST_NOTE}”")
    a("")
    a(_table(["size_advice", "Message"], [[f"`{k}`", v] for k, v in C.FIT_MESSAGES.items()]))
    a("")
    rows = []
    for s in cat:
        f = rules.fit_advice(s, cat)
        rows.append([s, name[s], f["size_advice"], f["size_risk_score"], f"{f['fit_confidence']:.2f}",
                     f["return_risk_tier"], "**yes**" if f["handoff"] else "no"])
    a(_table(["SKU", "Product", "size_advice", "risk score", "fit_confidence", "return risk", "handoff"], rows))
    a("")

    # --- Routing --------------------------------------------------------------
    a("## 6. Fulfilment routing (simulated stock)")
    a("")
    a("Offered options per line:")
    a("")
    a(f"- **BOPIS** if `bopis_candidate` and some store has ≥ {C.SAFETY_STOCK} units and ≥ the line quantity.")
    a(f"- **Ship-from-store** if `ship_from_store_candidate` and some store has ≥ {C.SAFETY_STOCK} units and ≥ the line quantity.")
    a("- **DC ship** is always offered for purchasable items. No delivery date is shown.")
    a("- **Notify-me** is the only option for blocked items (OutRun).")
    a("")
    a("**The shopper chooses among the offered options.** The engine pre-selects one by default, in the order "
      + " → ".join(f"`{o}`" for o in C.ROUTE_AUTO_SELECT_ORDER)
      + ". A shopper's `preferred` choice wins whenever it is offered. For example, scenario 4 selects "
      "ship-from-store for the Hustle 6.0, which is also BOPIS-eligible.")
    a("")
    a(f"- A store with 1 unit shows “{C.LIMITED_STOCK_MESSAGE}” and is never auto-selected.")
    a(f"- Lines with `split_shipment_risk == \"{C.SPLIT_RISK_CONSOLIDATE}\"` prefer one store that can fill all of them over splitting.")
    a("- No response ever contains a delivery date. Every stock figure carries `simulated: true`.")
    a("")
    r = rules.route({"lines": [{"sku_id": s, "qty": 1} for s in cat]}, catalog=cat)
    rows = []
    for l in r["lines"]:
        stock = ", ".join(f"{x['store_id']}={x['units']}" for x in l["store_stock"]) or "none listed"
        store = l["selected_store"]["store_id"] if l["selected_store"] else "—"
        rows.append([l["sku_id"], name[l["sku_id"]], stock + " (simulated)", ", ".join(l["offered"]),
                     f"{l['selected']} @ {store}" if l["selected_store"] else l["selected"]])
    a(_table(["SKU", "Product", "Store units", "Offered", "Default selection"], rows))
    a("")

    # --- Adapter fixes --------------------------------------------------------
    a("## 7. Adapter data fixes (Member 2, draft)")
    a("")
    a("Applied in `backend/adapter.py`. The source files are never edited, and every change appears in the product's `derived` field for the Inspector.")
    a("")
    a(f"1. `margin.promo_stack_risk` is split into two flags. Tiers do not change.")
    a(f"   - `stacked_code`: {', '.join(f'{s} ({name[s]})' for s in C.STACKED_CODE_SKUS)}")
    a(f"   - `sale_tag_no_price`: {', '.join(f'{s} ({name[s]})' for s in C.SALE_TAG_NO_PRICE_SKUS)}")
    a(f"   - Pending Member 1 confirmation: {', '.join(C.SALE_TAG_PENDING_CONFIRMATION_SKUS)}")
    a("2. `fit_confidence = round(1 − size_risk_score / 250, 2)`.")
    a(f"3. BOPIS override: outerwear with a non-null price → `bopis_candidate = true` "
      f"({', '.join(f'{s} ({name[s]})' for s in C.EXPECTED_BOPIS_OVERRIDE_SKUS)}).")
    a("4. Joined from `prototype_feed.json`: `bundle_role` and `SIMULATED_store_stock` only. Colour lists come from the PIM, because the feed's lists are truncated.")
    a("")

    # --- Report numbers -------------------------------------------------------
    a("## 8. Numbers the report relies on")
    a("")
    a("Changing any of these needs a flag to the team.")
    a("")
    rn = C.REPORT_NUMBERS
    a(_table(["Number", "Value"], [
        ["FY2026 gross margin", f"{rn['fy2026_gross_margin_pct']}%"],
        ["GM floor", f"{rn['gm_floor_pct']:.0f}%"],
        ["E-commerce revenue FY2026", f"≈ ${rn['ecom_revenue_fy2026_usd_m']}M (DTC ${rn['dtc_revenue_fy2026_usd_m']:,}M × {rn['ecom_share_of_dtc_pct']}%)"],
        ["Tier counts", " / ".join(f"{k} {v}" for k, v in rn["tier_counts"].items())],
        ["High return-risk SKUs", f"{rn['high_risk_sku_count']}: {', '.join(C.HIGH_RISK_SKUS)}"],
    ]))
    a("")
    a("Baseline assumptions (labelled benchmarks, used only in docs text, never in logic):")
    a("")
    a(_table(["Metric", "Value", "Source"], [[b["metric"], b["value"], b["source"]] for b in C.BENCHMARKS]))
    a("")

    # --- Try-on -------------------------------------------------------------------
    a("## 9. AI styling preview (virtual try-on)")
    a("")
    a(f"Appearance, not fit. Every preview is watermarked server-side with “{C.TRYON_CAPTION}”, and the fit-advice card "
      "(section 5) is always shown next to it. The shopper's photo is processed in memory only: never written to disk, "
      "the logs or the audit database.")
    a("")
    a(_table(["Rule", "Value"], [
        ["Allowed products", ", ".join(f"{s} ({name[s]})" for s in C.TRYON_ALLOWED_SKUS)],
        ["Excluded products", ", ".join(f"{s} ({why})" for s, why in C.TRYON_EXCLUDED_SKUS.items())],
        ["Product photos never sent to the model", ", ".join(f"{f}: {why}" for f, why in C.TRYON_PHOTO_BLOCKED.items())],
        ["Consents (all required)", " · ".join(C.TRYON_CONSENTS.values())],
        ["Upload", f"JPG or PNG (checked by content), ≤ {C.TRYON_MAX_UPLOAD_BYTES // (1024 * 1024)} MB, EXIF removed, "
                   f"long edge ≤ {C.TRYON_MAX_LONG_EDGE_PX} px"],
        ["Caps (separate from chat)", f"{C.MAX_TRYON_PER_SESSION} previews per session; ${C.TRYON_DAILY_BUDGET_USD:.2f} per day"],
        ["Refused requests", "body modification, someone else's photo, sexualised edits, under-18 (before any paid call)"],
        ["Image model", f"`{C.DEFAULT_IMAGE_MODEL}`, quality {C.TRYON_QUALITY_DEV} (development) / "
                        f"{C.TRYON_QUALITY_RECORDING} (replay recordings); output 1024x1536 (portrait), 1536x1024 "
                        "(landscape) or 1024x1024 (square), matching the photo, which is padded, never cropped"],
    ]))
    a("")
    a("### 9.1 Region control: only the product's region can change")
    a("")
    a("The image model regenerates the whole picture, and a prompt cannot guarantee that the rest of the outfit or "
      "the face stays the same (error log E-27, E-30). So code does it: body points are located on the photo "
      f"locally (MediaPipe Pose Landmarker, `{C.TRYON_POSE_MODEL['file']}`, SHA-256 pinned; plus hair and face outlines "
      f"from the Selfie Multiclass Segmenter, `{C.TRYON_SEGMENT_MODEL['file']}`, when installed), the product's region "
      "is drawn from them, and the generated pixels are kept only inside that region. Around its edge, a band of "
      f"{C.TRYON_BAND_FRAC:.1%} of the height takes the model's pixel only where the model changed it, then a "
      f"{C.TRYON_SEAM_FEATHER_PX:g} px soft edge (E-33: a wide soft edge showed both images at once). Every pixel outside, "
      "and every protected pixel (the face, and the hair for tops and bags), is copied back from the original photo.")
    a("")
    a(_table(["Category", "Edit region"],
             [[cat, C.TRYON_REGION_DESCRIPTION[kind]] for cat, kind in C.TRYON_REGION_BY_CATEGORY.items()]))
    a("")
    a(_table(["Check", "Rule", "Blocks?"], [
        ["Preservation", "every pixel outside the edit area, and every protected pixel, equals the original",
         "yes (by construction)"],
        ["Old item covered", f"the item being replaced (segmenter labels, connected to the region; e.g. a hood or "
                             f"high collar) joins the edit area; ≤ {C.TRYON_LEFTOVER_MAX:.0%} of it may still show "
                             "(bags replace nothing)", "yes"],
        ["Pose", f"a body point that moved more than {C.TRYON_POSE_MAX_SHIFT:g} torso lengths, or vanished, fails "
                 "if its limb crosses the edit edge before or after (the old limb would stay visible, e.g. floating "
                 "fingers); moves fully inside or fully outside the edit area are fine", "yes"],
        ["Ghosting", f"mean width of the visible mix of two images along the edit edge ≤ "
                     f"{C.TRYON_GHOST_MAX_WIDTH_PX:g} px (catches double exposure, e.g. old hair through a new cap)",
         "yes"],
        ["Boundary alignment", f"local structure correlation just outside the region ≥ {C.TRYON_ALIGNMENT_MIN} "
                               "(catches a moved or rescaled person, which would show as a doubled edge)", "yes"],
        ["Region changed", f"≥ {C.TRYON_REGION_CHANGED_MIN:.0%} of the region's core changed by more than "
                           f"{C.TRYON_CHANGE_PIXEL_DELTA}/255 (catches a preview without the product)", "yes"],
        ["Drift", "share of pixels outside the region the model changed visibly (what compositing undid)",
         "no (reported)"],
        ["Retry", f"{C.TRYON_MAX_ATTEMPTS - 1} retry when a blocking check fails, then “Preview unavailable”; a retry "
                  "costs money but is not another preview for the cap", "—"],
        ["Mask hint", "the region is also sent to the image API as a mask" if C.TRYON_SEND_MASK_HINT
         else "not sent (the API mask is guidance only)", "—"],
        ["Photo requirements", "the region's body points must be visible (e.g. both feet for shoes); one person only",
         "yes (before any paid call)"],
    ]))
    a("")
    a(f"Bags are the only category in which clothing can change, and only under the straps; their caption adds "
      f"“{C.TRYON_CAPTION_BAG_NOTE}”.")
    a("")
    return "\n".join(L)


def main() -> int:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(render(), encoding="utf-8")
    print(f"wrote {OUT_PATH.relative_to(Path.cwd()) if OUT_PATH.is_relative_to(Path.cwd()) else OUT_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
