"""§3.3 invariants and §3.2 derived fields."""
import copy
import hashlib
from collections import Counter

import pytest

from backend import adapter
from backend import constants as C


def test_exactly_15_products_14_priced(catalog):
    assert len(catalog) == 15
    assert sum(p["price"] is not None for p in catalog.values()) == 14


def test_outrun_blocked(catalog):
    p = catalog["UA-1377043"]
    assert p["price"] is None
    assert p["margin"]["margin_tier"] == "UNVERIFIED"
    assert p["governance"]["human_review_status"] == "blocked_pending_data"
    assert p["purchasable"] is False
    assert [s for s, q in catalog.items() if not q["purchasable"]] == ["UA-1377043"]


def test_tier_counts(catalog):
    assert Counter(p["margin"]["margin_tier"] for p in catalog.values()) == {
        "C_erosion": 6, "B_watch": 5, "A_protect": 3, "UNVERIFIED": 1}


def test_high_return_risk_set(catalog):
    high = {s for s, p in catalog.items() if p["fit_sizing"]["return_risk_tier"] == "high"}
    assert high == {"UA-1366072", "UA-6003983", "UA-1386424", "UA-3026179"}


def test_stock_only_simulated(catalog):
    for p in catalog.values():
        assert p["availability"]["stock_signal"] == "not_machine_readable"
        assert p["stock"]["simulated"] is True
        assert all(r["simulated"] is True for r in p["stock"]["stores"])


def test_stock_and_bundle_role_joined_from_feed(catalog, raw_feed):
    for fp in raw_feed["products"]:
        p = catalog[fp["sku_id"]]
        assert p["bundle_role"] == fp["bundle_role"]
        assert [(r["store_id"], r["units"]) for r in p["stock"]["stores"]] == \
               [(r["store_id"], r["units"]) for r in fp["SIMULATED_store_stock"]]


def test_full_colour_list_from_pim_not_feed(catalog, raw_pim):
    for src in raw_pim:
        assert catalog[src["sku_id"]]["variants"]["colors"] == src["variants"]["colors"]


def test_fix1_promo_stack_split(catalog):
    stacked = {s for s, p in catalog.items() if p["margin"]["stacked_code"]}
    sale_tag = {s for s, p in catalog.items() if p["margin"]["sale_tag_no_price"]}
    assert stacked == {"UA-3026175", "UA-3027523"}
    assert sale_tag == {"UA-1388823", "UA-1386424", "UA-1384672"}
    assert not stacked & sale_tag


def test_fix1_tiers_unchanged(catalog, raw_pim):
    for src in raw_pim:
        assert catalog[src["sku_id"]]["margin"]["margin_tier"] == src["margin"]["margin_tier"]


def test_fix1_pending_confirmation_flags(catalog):
    for s in ("UA-1386424", "UA-1384672"):
        assert catalog[s]["derived"]["margin.sale_tag_no_price"]["pending_confirmation"] is True
    assert "pending_confirmation" not in catalog["UA-1388823"]["derived"]["margin.sale_tag_no_price"]


def test_fix2_fit_confidence(catalog):
    for p in catalog.values():
        score = p["fit_sizing"]["size_risk_score"]
        assert p["fit_sizing"]["fit_confidence"] == round(1 - score / 250, 2)
    assert catalog["UA-1366072"]["fit_sizing"]["fit_confidence"] == 0.74   # score 65
    assert catalog["UA-1384672"]["fit_sizing"]["fit_confidence"] == 0.98   # score 5


def test_fit_confidence_equivalence_with_high_tier(catalog):
    # §4.1 note: high tier is equivalent to fit_confidence <= 0.80 on this dataset
    for p in catalog.values():
        is_high = p["fit_sizing"]["return_risk_tier"] == "high"
        assert is_high == (p["fit_sizing"]["fit_confidence"] <= C.FIT_HANDOFF_CONFIDENCE_EQUIV)


def test_fix3_bopis_override_only_swacket(catalog, raw_pim):
    changed = {s for s, p in catalog.items() if "omnichannel.bopis_candidate" in p["derived"]}
    assert changed == {"UA-1375127"}
    assert catalog["UA-1375127"]["omnichannel"]["bopis_candidate"] is True
    assert catalog["UA-1377043"]["omnichannel"]["bopis_candidate"] is False   # outerwear but no price
    src = {r["sku_id"]: r for r in raw_pim}
    for s, p in catalog.items():
        if s != "UA-1375127":
            assert p["omnichannel"]["bopis_candidate"] == src[s]["omnichannel"]["bopis_candidate"]


def test_every_derived_entry_has_reason(catalog):
    expected = {"bundle_role", "stock", "margin.stacked_code", "margin.sale_tag_no_price",
                "fit_sizing.fit_confidence", "purchasable"}
    for p in catalog.values():
        assert expected <= set(p["derived"])
        for entry in p["derived"].values():
            assert entry["reason"] and entry["kind"] in ("added", "changed")


def test_source_files_not_modified_and_inputs_not_mutated(raw_pim, raw_feed):
    before = (hashlib.sha256(adapter.PIM_PATH.read_bytes()).hexdigest(),
              hashlib.sha256(adapter.FEED_PATH.read_bytes()).hexdigest())
    pim_copy, feed_copy = copy.deepcopy(raw_pim), copy.deepcopy(raw_feed)
    adapter.build_catalog(raw_pim, raw_feed)
    assert raw_pim == pim_copy and raw_feed == feed_copy
    after = (hashlib.sha256(adapter.PIM_PATH.read_bytes()).hexdigest(),
             hashlib.sha256(adapter.FEED_PATH.read_bytes()).hexdigest())
    assert before == after


def test_get_catalog_returns_copies():
    a = adapter.get_catalog()
    a["UA-1326413"]["price"] = 0
    assert adapter.get_catalog()["UA-1326413"]["price"] == 21.0


def test_invariant_violation_raises(raw_pim, raw_feed):
    broken = copy.deepcopy(raw_pim)
    broken[0]["margin"]["margin_tier"] = "B_watch"
    with pytest.raises(adapter.AdapterInvariantError):
        adapter.build_catalog(broken, raw_feed)


def test_promo_split_guard_raises_on_data_drift(raw_pim, raw_feed):
    broken = copy.deepcopy(raw_pim)
    next(r for r in broken if r["sku_id"] == "UA-1326413")["margin"]["promo_stack_risk"] = True
    with pytest.raises(adapter.AdapterInvariantError):
        adapter.build_catalog(broken, raw_feed)
