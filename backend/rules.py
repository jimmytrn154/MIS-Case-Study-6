"""Deterministic rules engine (CLAUDE.md §4). Pure functions; no I/O, no randomness, no LLM.

Every price, discount, GM, stock, fit-handoff and routing figure shown in the UI comes from here.
Each function takes an optional `catalog` (sku_id -> adapted product). It defaults to adapter.get_catalog().
"""
from __future__ import annotations

import math
from typing import Any, Iterable, Optional, Union

from backend import constants as C

Catalog = dict[str, dict]
Cart = dict[str, Any]   # {"lines": [{"sku_id": str, "qty": int, "fulfilment"?: str}], "fulfilment"?: str}


def _catalog(catalog: Optional[Catalog]) -> Catalog:
    if catalog is not None:
        return catalog
    from backend import adapter
    return adapter.get_catalog()


def _product(sku_id: str, catalog: Catalog) -> dict:
    if sku_id not in catalog:
        raise KeyError(f"unknown sku_id {sku_id}")
    return catalog[sku_id]


def _pct1(x: float) -> float:
    return round(x * 100, 1)


# ---------------------------------------------------------------------------
# §4.2 Modeled GM
# ---------------------------------------------------------------------------
def gm_after(gm_current: float, d: float) -> float:
    """Modeled GM after an extra discount d on the current price. Fractions in, fraction out."""
    if not 0 <= d < 1:
        raise ValueError("discount must be in [0, 1)")
    return 1 - (1 - gm_current) / (1 - d)


def gm_current_of(product: dict) -> Optional[float]:
    pct = product["margin"].get("modeled_gm_at_current_price_pct")
    return None if pct is None else pct / 100


# ---------------------------------------------------------------------------
# §4.3 max_discount
# ---------------------------------------------------------------------------
def max_discount(sku_id: str, catalog: Optional[Catalog] = None) -> dict:
    """Largest extra discount the engine allows for a SKU.

    Returns {sku_id, tier, status: ok|blocked, max_discount, max_discount_pct, gm_current, gm_after, reason, label}.
    """
    cat = _catalog(catalog)
    p = _product(sku_id, cat)
    tier = p["margin"]["margin_tier"]
    policy = C.TIER_DISCOUNT_POLICY[tier]
    gm = gm_current_of(p)
    base = {"sku_id": sku_id, "tier": tier, "label": C.GM_LABEL}

    if tier == C.TIER_UNVERIFIED or not p["purchasable"]:
        return {**base, "status": "blocked", "max_discount": 0.0, "max_discount_pct": 0,
                "gm_current": gm, "gm_after": None, "reason": C.TIER_DISCOUNT_POLICY[C.TIER_UNVERIFIED]["reason"]}

    if policy["max_discount"] is not None:          # A and C: fixed policy (0)
        pct = int(round(policy["max_discount"] * 100))
    else:                                            # B: min(cap, floor headroom), floored to whole percent
        headroom = 1 - (1 - gm) / (1 - C.GM_FLOOR)
        # epsilon guards float noise such as 0.0999999 -> 9
        headroom_pct = max(0, math.floor(headroom * 100 + 1e-9))
        pct = min(int(round(C.B_TIER_MAX_DISCOUNT * 100)), headroom_pct)
    d = pct / 100
    return {**base, "status": "ok", "max_discount": d, "max_discount_pct": pct,
            "gm_current": gm, "gm_after": gm_after(gm, d), "reason": policy["reason"]}


# ---------------------------------------------------------------------------
# §4.4 Promo codes
# ---------------------------------------------------------------------------
_CODE_SEPARATORS = [",", "+", "&", ";", "/", " AND ", " "]


def _parse_codes(code: Union[str, Iterable[str], None]) -> list[str]:
    if code is None:
        return []
    if isinstance(code, str):
        raw = [f" {code.upper()} "]
        for sep in _CODE_SEPARATORS:
            raw = [piece for chunk in raw for piece in chunk.split(sep)]
        return [c.strip() for c in raw if c.strip()]
    codes: list[str] = []
    for c in code:
        codes.extend(_parse_codes(c))
    return codes


def _line_view(line: dict, cat: Catalog) -> dict:
    p = _product(line["sku_id"], cat)
    qty = int(line.get("qty", 1))
    if qty < 1:
        raise ValueError("qty must be >= 1")
    return {"sku_id": p["sku_id"], "name": p["identity"]["product_name_clean"], "qty": qty,
            "tier": p["margin"]["margin_tier"], "bundle_role": p["bundle_role"],
            "price": p["price"], "list_price": p["pricing"]["list_price_usd"],
            "purchasable": p["purchasable"], "fulfilment": line.get("fulfilment"), "product": p}


def _gm_row(lv: dict, d: float) -> dict:
    gm = gm_current_of(lv["product"])
    after = gm_after(gm, d)
    # ok = "the engine's discount did not push GM under the floor". C-tier items can already sit
    # below the floor at their current (marked-down) price; with 0% discount that is not a rule breach.
    return {"sku_id": lv["sku_id"], "tier": lv["tier"], "gm_current": gm, "discount": d,
            "gm_after": after, "gm_floor": C.GM_FLOOR,
            "ok": d == 0 or after >= C.GM_FLOOR - 1e-12,
            "below_floor_at_current_price": gm < C.GM_FLOOR,
            "label": C.GM_LABEL}


def validate_code(code: Union[str, Iterable[str], None], cart: Cart, catalog: Optional[Catalog] = None) -> dict:
    """Validate a promo code against a cart.

    Returns {valid, code, reason, line_discounts[], shipping, points, gm_check[], escalate, totals, label}.
    Blocked lines (UNVERIFIED) always get 0% with status "blocked" and are excluded from totals.
    """
    cat = _catalog(catalog)
    lines = [_line_view(l, cat) for l in cart.get("lines", [])]
    sellable = [lv for lv in lines if lv["purchasable"]]
    codes = _parse_codes(code)

    result: dict[str, Any] = {"valid": False, "code": None, "reason": None, "line_discounts": [],
                              "shipping": "standard", "points": 0, "points_status": None,
                              "gm_check": [], "escalate": None, "label": C.PROMO_LABEL}
    line_discount: dict[str, tuple[float, str]] = {lv["sku_id"]: (0.0, "no_code") for lv in sellable}

    def finish() -> dict:
        subtotal = discount_total = 0.0
        for lv in lines:
            if not lv["purchasable"]:
                result["line_discounts"].append({
                    "sku_id": lv["sku_id"], "qty": lv["qty"], "status": "blocked", "unit_price": None,
                    "discount": 0.0, "discount_pct": 0, "unit_discount_usd": 0.0, "line_total_usd": None,
                    "reason": C.TIER_DISCOUNT_POLICY[C.TIER_UNVERIFIED]["reason"]})
                continue
            d, why = line_discount[lv["sku_id"]]
            unit_off = round(lv["price"] * d, 2)
            line_total = round((lv["price"] - unit_off) * lv["qty"], 2)
            subtotal += lv["price"] * lv["qty"]
            discount_total += unit_off * lv["qty"]
            result["line_discounts"].append({
                "sku_id": lv["sku_id"], "qty": lv["qty"], "status": "ok", "unit_price": lv["price"],
                "discount": d, "discount_pct": int(round(d * 100)), "unit_discount_usd": unit_off,
                "line_total_usd": line_total, "reason": why})
            result["gm_check"].append(_gm_row(lv, d))
        result["totals"] = {"subtotal_usd": round(subtotal, 2), "discount_usd": round(discount_total, 2),
                            "total_usd": round(subtotal - discount_total, 2), "currency": "USD",
                            "excludes_blocked_lines": any(not lv["purchasable"] for lv in lines)}
        return result

    if not codes:
        result["reason"] = "no_code"
        return finish()
    if len(codes) > 1:
        result["reason"] = C.MULTI_CODE_REASON
        result["code"] = codes
        return finish()

    code_s = codes[0]
    result["code"] = code_s
    promo = C.PROMO_TABLE.get(code_s)
    if promo is None:
        result.update({"reason": C.UNKNOWN_CODE_RESULT["reason"], "escalate": C.UNKNOWN_CODE_RESULT["escalate"]})
        return finish()

    kind = promo["kind"]
    if kind == "retired":
        result["reason"] = promo["reason"]
        return finish()

    if kind == "line_discount":   # BUNDLE10
        roles = {lv["bundle_role"] for lv in sellable}
        if not ({"anchor", "add_on"} <= roles):
            result["reason"] = "bundle_requires_anchor_and_add_on"
            return finish()
        any_applied = False
        for lv in sellable:
            if lv["tier"] not in promo["applies_to_tiers"]:
                tier_reason = ("no_price_code_on_c_or_unverified" if lv["tier"] in C.NO_PROMO_TIERS
                               else C.TIER_DISCOUNT_POLICY[lv["tier"]]["reason"])
                line_discount[lv["sku_id"]] = (0.0, tier_reason)
                continue
            md = max_discount(lv["sku_id"], cat)
            d = min(promo["line_discount_cap"], md["max_discount"])
            capped = d < promo["line_discount_cap"]
            below_list = lv["list_price"] is not None and lv["price"] < lv["list_price"]
            why = "bundle10_capped_by_gm_floor" if capped else "bundle10_applied"
            if below_list:
                why += "_on_markdown_b_exception"
            line_discount[lv["sku_id"]] = (d, why)
            any_applied = any_applied or d > 0
        result["valid"] = any_applied
        result["reason"] = "ok" if any_applied else "no_b_tier_items_in_bundle"
        return finish()

    if kind == "shipping":   # SHIPFREE
        if any(lv["tier"] in (C.TIER_A, C.TIER_B) for lv in sellable):
            result.update({"valid": True, "reason": "ok", "shipping": promo["shipping"]})
        else:
            result["reason"] = "requires_a_or_b_item"
        return finish()

    if kind == "points":   # PICKUP
        # Once per order, if at least one sellable line is BOPIS (team decision 2026-11-29).
        # A cart-level "fulfilment": "bopis" means every line is BOPIS and also qualifies.
        any_bopis = any(lv["fulfilment"] == C.OPTION_BOPIS for lv in sellable) or (
            cart.get("fulfilment") == C.OPTION_BOPIS and bool(sellable))
        if any_bopis:
            result.update({"valid": True, "reason": "ok", "points": promo["points"],
                           "points_status": C.PICKUP_POINTS_STATUS})
        else:
            result["reason"] = "requires_bopis_fulfilment"
        return finish()

    raise AssertionError(f"unhandled promo kind {kind}")   # pragma: no cover


# ---------------------------------------------------------------------------
# §4.5 Fit advice
# ---------------------------------------------------------------------------
def fit_advice(sku_id: str, catalog: Optional[Catalog] = None) -> dict:
    cat = _catalog(catalog)
    p = _product(sku_id, cat)
    fs = p["fit_sizing"]
    handoff = fs["return_risk_tier"] == C.FIT_HANDOFF_TIER
    parts = [C.FIT_MESSAGES[fs["size_advice"]]]
    if fs["fit_conflict"]:
        parts.append(C.FIT_CONFLICT_MESSAGE)
    if handoff:
        parts.append(C.FIT_HANDOFF_MESSAGE)
    return {
        "sku_id": sku_id,
        "fit_class": fs["fit_class"],
        "fit_conflict": fs["fit_conflict"],
        "size_advice": fs["size_advice"],
        "size_risk_score": fs["size_risk_score"],
        "fit_confidence": fs["fit_confidence"],
        "return_risk_tier": fs["return_risk_tier"],
        "drivers": list(fs["return_risk_drivers"]),
        "handoff": handoff,
        "handoff_queue": C.FIT_HANDOFF_QUEUE if handoff else None,
        "message": " ".join(parts),
        "size_list_note": C.SIZE_LIST_NOTE,
        "length_options": list(fs["length_options"]),
        "width_options": list(fs["width_options"]),
    }


# ---------------------------------------------------------------------------
# §4.6 Routing
# ---------------------------------------------------------------------------
def stock_status(units: int) -> str:
    if units >= C.SAFETY_STOCK:
        return C.STOCK_STATUS_AVAILABLE
    if units >= 1:
        return C.STOCK_STATUS_LIMITED
    return C.STOCK_STATUS_NONE


def _store_rows(p: dict) -> list[dict]:
    rows = []
    for s in p["stock"]["stores"]:
        st = stock_status(s["units"])
        row = {"store_id": s["store_id"], "label": s["label"], "type": s["type"], "units": s["units"],
               "status": st, "simulated": True}
        if st == C.STOCK_STATUS_LIMITED:
            row["message"] = C.LIMITED_STOCK_MESSAGE
        rows.append(row)
    return rows


def _fillable(row: dict, qty: int) -> bool:
    return row["status"] == C.STOCK_STATUS_AVAILABLE and row["units"] >= qty


def _pick_store(candidates: list[dict]) -> Optional[dict]:
    # deterministic: most units, then store_id order
    return sorted(candidates, key=lambda r: (-r["units"], r["store_id"]))[0] if candidates else None


def route(cart: Cart, preferred: Union[str, dict, None] = None, catalog: Optional[Catalog] = None) -> dict:
    """Fulfilment options per cart line. Never outputs a delivery date; every stock figure is simulated.

    `preferred` is an option name applied to every line where it is offered, or {sku_id: option}.
    Default auto-select order: constants.ROUTE_AUTO_SELECT_ORDER. The shopper may choose any offered option.
    """
    cat = _catalog(catalog)
    out_lines = []

    for line in cart.get("lines", []):
        p = _product(line["sku_id"], cat)
        qty = int(line.get("qty", 1))
        om = p["omnichannel"]
        rows = _store_rows(p)
        fill = [r for r in rows if _fillable(r, qty)]
        options: list[dict] = []
        notes: list[str] = []

        if not p["purchasable"]:
            options.append({"type": C.OPTION_NOTIFY_ME, "reason": "blocked_pending_data"})
        else:
            if om["bopis_candidate"] and fill:
                options.append({"type": C.OPTION_BOPIS, "stores": [dict(r) for r in fill], "simulated": True})
            if om["ship_from_store_candidate"] and fill:
                options.append({"type": C.OPTION_SHIP_FROM_STORE, "stores": [dict(r) for r in fill], "simulated": True})
            options.append({"type": C.OPTION_DC_SHIP, "note": C.DC_SHIP_NOTE})
        if any(r["status"] == C.STOCK_STATUS_LIMITED for r in rows):
            notes.append("A store shows 1 unit: limited, check with store. Never auto-selected.")

        offered = [o["type"] for o in options]
        pref = preferred.get(p["sku_id"]) if isinstance(preferred, dict) else preferred
        if pref and pref in offered:
            selected, how = pref, "preferred"
        else:
            if pref:
                notes.append(f"Preferred option '{pref}' not offered for this item.")
            selected = next((o for o in C.ROUTE_AUTO_SELECT_ORDER if o in offered), C.OPTION_NOTIFY_ME)
            how = "auto"

        sel_opt = next(o for o in options if o["type"] == selected)
        out_lines.append({
            "sku_id": p["sku_id"], "qty": qty, "purchasable": p["purchasable"],
            "split_shipment_risk": om["split_shipment_risk"],
            "store_stock": rows, "options": options, "offered": offered,
            "selected": selected, "selection": how,
            "selected_store": _pick_store(sel_opt.get("stores", [])),
            "notes": notes, "simulated": True,
        })

    # Prefer one store for all medium split-risk lines that ship/pick up from a store.
    consolidation = {"applied": False, "store_id": None, "skus": []}
    medium = [l for l in out_lines if l["split_shipment_risk"] == C.SPLIT_RISK_CONSOLIDATE
              and l["selected"] in (C.OPTION_BOPIS, C.OPTION_SHIP_FROM_STORE)]
    if len(medium) >= 2:
        def stores_for(l: dict) -> dict[str, dict]:
            opt = next(o for o in l["options"] if o["type"] == l["selected"])
            return {r["store_id"]: r for r in opt["stores"]}
        common = set.intersection(*(set(stores_for(l)) for l in medium))
        if common:
            best = sorted(common, key=lambda sid: (-sum(stores_for(l)[sid]["units"] for l in medium), sid))[0]
            for l in medium:
                l["selected_store"] = stores_for(l)[best]
            consolidation = {"applied": True, "store_id": best, "skus": [l["sku_id"] for l in medium]}
        else:
            consolidation["reason"] = "no single store can fill all medium split-risk lines"

    return {"lines": out_lines, "consolidation": consolidation, "simulated": True,
            "stock_label": C.SIMULATED_STOCK_LABEL,
            "note": "No delivery dates are shown. The shopper chooses among offered options."}
