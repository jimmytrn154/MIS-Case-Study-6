"""Load Member 1's PIM + simulated stock and apply Member 2's data fixes (CLAUDE.md §3).

The source JSON files are READ ONLY. Every change or addition is made on a deep copy and
recorded in the product's `derived` dict, keyed by field path, with a reason. The Inspector
overlay displays it. Invariants (§3.3) are asserted at load.
"""
from __future__ import annotations

import copy
import json
import logging
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any

from backend import constants as C
from backend.config import DATA_DIR

log = logging.getLogger("adapter")

PIM_PATH = DATA_DIR / "pim_enriched.json"
FEED_PATH = DATA_DIR / "prototype_feed.json"


class AdapterInvariantError(AssertionError):
    """Raised when the source data breaks a §3.3 invariant or a §3.2 fix assumption."""


def _check(cond: bool, msg: str) -> None:
    if not cond:
        raise AdapterInvariantError(msg)


def _record(product: dict, field: str, old: Any, new: Any, reason: str, kind: str, **extra: Any) -> None:
    entry = {"kind": kind, "old": old, "new": new, "reason": reason, "by": "adapter.py (Member 2)"}
    entry.update(extra)
    product["derived"][field] = entry
    log.info("derived %s %s: %r -> %r (%s)", product["sku_id"], field, old, new, reason)


def _load_json(path: Path) -> Any:
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def build_catalog(pim: list[dict], feed: dict) -> dict[str, dict]:
    """Pure transform: (PIM records, feed) -> {sku_id: adapted product}. Inputs are not mutated."""
    stores = {s["store_id"]: s for s in feed["stores"]}
    feed_by_sku = {p["sku_id"]: p for p in feed["products"]}
    catalog: dict[str, dict] = {}

    stacked = set(C.STACKED_CODE_SKUS)
    sale_tag = set(C.SALE_TAG_NO_PRICE_SKUS)
    pending = set(C.SALE_TAG_PENDING_CONFIRMATION_SKUS)

    for src in pim:
        sku = src["sku_id"]
        _check(sku in feed_by_sku, f"{sku} missing from prototype_feed.json")
        fp = feed_by_sku[sku]
        p = copy.deepcopy(src)
        p["derived"] = {}

        # --- Feed joins (only stores[] / SIMULATED_store_stock / bundle_role, §3.1) ---
        p["bundle_role"] = fp["bundle_role"]
        _record(p, "bundle_role", None, fp["bundle_role"],
                "PIM lacks bundle_role; taken from prototype_feed.json", "added")

        stock_rows = []
        for row in fp["SIMULATED_store_stock"]:
            store = stores[row["store_id"]]
            stock_rows.append({
                "store_id": row["store_id"],
                "label": row["label"],
                "type": store["type"],
                "units": row["units"],
                "simulated": True,
            })
        p["stock"] = {"simulated": True, "label": C.SIMULATED_STOCK_LABEL, "stores": stock_rows}
        _record(p, "stock", None, "SIMULATED_store_stock",
                "Store inventory is not public; joined simulated stock (seed 42) from prototype_feed.json", "added",
                simulated=True)

        # --- Fix 1: split margin.promo_stack_risk (tiers unchanged) ---
        psr = p["margin"]["promo_stack_risk"]
        is_stacked = sku in stacked
        is_sale_tag = sku in sale_tag
        _check(psr == (is_stacked or is_sale_tag),
               f"{sku}: promo_stack_risk={psr} disagrees with the §3.2 split lists")
        p["margin"]["stacked_code"] = is_stacked
        p["margin"]["sale_tag_no_price"] = is_sale_tag
        _record(p, "margin.stacked_code", None, is_stacked,
                "Split of promo_stack_risk: a sale price plus an extra code stacked on it (margin leak)"
                if is_stacked else "Split of promo_stack_risk: no stacked code observed", "added")
        sale_extra = {"pending_confirmation": True} if sku in pending else {}
        _record(p, "margin.sale_tag_no_price", None, is_sale_tag,
                ("Split of promo_stack_risk: 'Sale' tag shown without a sale price"
                 + (" (pending Member 1 confirmation)" if sku in pending else ""))
                if is_sale_tag else "Split of promo_stack_risk: no sale-tag-without-price observed",
                "added", **sale_extra)

        # --- Fix 2: fit_confidence ---
        score = p["fit_sizing"]["size_risk_score"]
        fc = round(1 - score / C.FIT_CONFIDENCE_DIVISOR, C.FIT_CONFIDENCE_DECIMALS)
        p["fit_sizing"]["fit_confidence"] = fc
        _record(p, "fit_sizing.fit_confidence", None, fc,
                f"fit_confidence = round(1 - size_risk_score({score}) / {C.FIT_CONFIDENCE_DIVISOR}, 2)", "added")

        # --- Fix 3: BOPIS override for priced outerwear ---
        if (p["identity"]["category"] == C.BOPIS_OVERRIDE_CATEGORY
                and p["pricing"]["current_price_usd"] is not None
                and not p["omnichannel"]["bopis_candidate"]):
            p["omnichannel"]["bopis_candidate"] = True
            _record(p, "omnichannel.bopis_candidate", False, True,
                    "Outerwear with a verified price is a BOPIS candidate (Member 2 routing decision)", "changed")

        # --- Convenience fields (derived, never invented) ---
        price = p["pricing"]["current_price_usd"]
        purchasable = (price is not None
                       and p["margin"]["margin_tier"] != C.TIER_UNVERIFIED
                       and p["governance"]["human_review_status"] != C.BLOCKED_REVIEW_STATUS)
        p["price"] = price
        p["purchasable"] = purchasable
        _record(p, "purchasable", None, purchasable,
                "price present, tier verified and not blocked_pending_data" if purchasable
                else "Blocked: price missing / UNVERIFIED / blocked_pending_data", "added")

        catalog[sku] = p

    _check(len(catalog) == len(pim), "duplicate sku_id in PIM")
    assert_invariants(catalog)
    return catalog


def assert_invariants(catalog: dict[str, dict]) -> None:
    """§3.3 invariants plus the assumptions the §3.2 fixes rely on."""
    _check(len(catalog) == C.EXPECTED_PRODUCT_COUNT,
           f"expected {C.EXPECTED_PRODUCT_COUNT} products, got {len(catalog)}")
    priced = [s for s, p in catalog.items() if p["price"] is not None]
    _check(len(priced) == C.EXPECTED_PRICED_COUNT, f"expected {C.EXPECTED_PRICED_COUNT} priced, got {len(priced)}")

    _check(C.BLOCKED_SKU in catalog, f"{C.BLOCKED_SKU} missing")
    b = catalog[C.BLOCKED_SKU]
    _check(b["price"] is None, f"{C.BLOCKED_SKU} should have price null")
    _check(b["margin"]["margin_tier"] == C.TIER_UNVERIFIED, f"{C.BLOCKED_SKU} should be UNVERIFIED")
    _check(b["governance"]["human_review_status"] == C.BLOCKED_REVIEW_STATUS,
           f"{C.BLOCKED_SKU} should be {C.BLOCKED_REVIEW_STATUS}")

    tiers = Counter(p["margin"]["margin_tier"] for p in catalog.values())
    _check(dict(tiers) == C.EXPECTED_TIER_COUNTS, f"tier counts {dict(tiers)} != {C.EXPECTED_TIER_COUNTS}")

    high = {s for s, p in catalog.items() if p["fit_sizing"]["return_risk_tier"] == C.FIT_HANDOFF_TIER}
    _check(high == set(C.HIGH_RISK_SKUS), f"high-risk set {sorted(high)} != {sorted(C.HIGH_RISK_SKUS)}")

    overridden = {s for s, p in catalog.items() if "omnichannel.bopis_candidate" in p["derived"]}
    _check(overridden == set(C.EXPECTED_BOPIS_OVERRIDE_SKUS),
           f"BOPIS override hit {sorted(overridden)}, expected {C.EXPECTED_BOPIS_OVERRIDE_SKUS}")

    for s, p in catalog.items():
        _check(p["availability"]["stock_signal"] == "not_machine_readable",
               f"{s}: PIM must not carry real stock")
        _check(p["stock"]["simulated"] is True and all(r["simulated"] is True for r in p["stock"]["stores"]),
               f"{s}: stock rows must be simulated")


@lru_cache(maxsize=1)
def _cached_catalog() -> dict[str, dict]:
    return build_catalog(_load_json(PIM_PATH), _load_json(FEED_PATH))


def get_catalog() -> dict[str, dict]:
    """Adapted catalog keyed by sku_id. Returns a deep copy so callers cannot mutate the cache."""
    return copy.deepcopy(_cached_catalog())


def get_product(sku_id: str) -> dict:
    cat = _cached_catalog()
    if sku_id not in cat:
        raise KeyError(f"unknown sku_id {sku_id}")
    return copy.deepcopy(cat[sku_id])


def get_stores() -> list[dict]:
    return copy.deepcopy(_load_json(FEED_PATH)["stores"])


def reload() -> None:
    _cached_catalog.cache_clear()


FILTER_KEYS = ("gender", "category", "activity", "climate", "fit_class", "water_protection", "width", "max_price")
# Width (contract change approved 2026-11-29): an exact fit_sizing.width_options value, or the derived group
# "wide" = has any wide_* option. "wide" groups existing PIM values; it adds no data.
WIDTH_GROUP_WIDE = "wide"


def _width_match(options: list[str], wanted: str) -> bool:
    return any(o.startswith("wide_") for o in options) if wanted == WIDTH_GROUP_WIDE else wanted in options


def filter_products(catalog: dict[str, dict], **filters: Any) -> list[dict]:
    """Parametric catalog filter (the future search_catalog tool). Unknown/empty filters are ignored.

    max_price excludes products without a verified price.
    """
    out = []
    for p in catalog.values():
        f = {k: v for k, v in filters.items() if k in FILTER_KEYS and v not in (None, "")}
        if "gender" in f and p["identity"]["gender"] != f["gender"]:
            continue
        if "category" in f and p["identity"]["category"] != f["category"]:
            continue
        if "activity" in f and f["activity"] not in p["performance"]["activities"]:
            continue
        if "climate" in f and p["performance"]["climate"] != f["climate"]:
            continue
        if "fit_class" in f and p["fit_sizing"]["fit_class"] != f["fit_class"]:
            continue
        if "water_protection" in f and p["performance"]["water_protection"] != f["water_protection"]:
            continue
        if "width" in f and not _width_match(p["fit_sizing"]["width_options"], f["width"]):
            continue
        if "max_price" in f and (p["price"] is None or p["price"] > float(f["max_price"])):
            continue
        out.append(p)
    return out


def facets(catalog: dict[str, dict]) -> dict[str, list[str]]:
    """Filter values that actually occur in the data (no invented options)."""
    vals: dict[str, set] = {k: set() for k in FILTER_KEYS if k != "max_price"}
    for p in catalog.values():
        vals["gender"].add(p["identity"]["gender"])
        vals["category"].add(p["identity"]["category"])
        vals["activity"].update(p["performance"]["activities"])
        vals["climate"].add(p["performance"]["climate"])
        vals["fit_class"].add(p["fit_sizing"]["fit_class"])
        vals["water_protection"].add(p["performance"]["water_protection"])
        vals["width"].update(p["fit_sizing"]["width_options"])
    if any(v.startswith("wide_") for v in vals["width"]):
        vals["width"].add(WIDTH_GROUP_WIDE)
    return {k: sorted(v) for k, v in vals.items()}
