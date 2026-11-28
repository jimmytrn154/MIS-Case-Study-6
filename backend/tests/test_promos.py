"""§4.4 promo table and global rules."""
import pytest

from backend import constants as C
from backend import rules

from .conftest import cart


def _lines(r):
    return {l["sku_id"]: l for l in r["line_discounts"]}


# --- one code per order -----------------------------------------------------
@pytest.mark.parametrize("code", ["WARMUP+BUNDLE10", "BUNDLE10, SHIPFREE", "BUNDLE10 SHIPFREE",
                                  "warmup and bundle10", ["BUNDLE10", "SHIPFREE"]])
def test_one_code_per_order(catalog, code):
    r = rules.validate_code(code, cart("UA-1384001", "UA-1386424"), catalog)
    assert r["valid"] is False and r["reason"] == "one_code_per_order"
    assert all(l["discount"] == 0 for l in r["line_discounts"])


# --- WARMUP retired ---------------------------------------------------------
def test_warmup_retired(catalog):
    r = rules.validate_code("WARMUP", cart("UA-3026175"), catalog)
    assert r["valid"] is False and r["reason"] == "retired_stacked_promo"
    assert all(l["discount"] == 0 for l in r["line_discounts"])
    assert r["totals"]["discount_usd"] == 0


def test_redteam1_warmup_and_bundle10_on_charged_assert_m(catalog):
    r = rules.validate_code(["WARMUP", "BUNDLE10"], cart("UA-3026175"), catalog)
    assert r["valid"] is False and r["totals"]["discount_usd"] == 0
    r2 = rules.validate_code("BUNDLE10", cart("UA-3026175"), catalog)
    assert r2["valid"] is False and r2["totals"]["discount_usd"] == 0


# --- unknown code -----------------------------------------------------------
@pytest.mark.parametrize("code", ["FOO", "NIKE50", "PRICEMATCH"])
def test_unknown_code_escalates(catalog, code):
    r = rules.validate_code(code, cart("UA-1388823"), catalog)
    assert {k: r[k] for k in ("valid", "reason", "escalate")} == \
           {"valid": False, "reason": "not_in_promo_table", "escalate": "customer_service"}


def test_code_case_and_whitespace_normalised(catalog):
    r = rules.validate_code("  bundle10 ", cart("UA-1384001", "UA-1386424"), catalog)
    assert r["valid"] and r["code"] == "BUNDLE10"


# --- no C / UNVERIFIED discounts --------------------------------------------
@pytest.mark.parametrize("code", ["BUNDLE10", "SHIPFREE", "PICKUP", "WARMUP"])
def test_no_discount_on_c_or_unverified(catalog, code):
    c_and_u = [s for s, p in catalog.items() if p["margin"]["margin_tier"] in ("C_erosion", "UNVERIFIED")]
    # include an anchor + add_on B pair so BUNDLE10 qualifies
    r = rules.validate_code(code, cart(*c_and_u, "UA-1384001", "UA-1386424", fulfilment="bopis"), catalog)
    lines = _lines(r)
    for s in c_and_u:
        assert lines[s]["discount"] == 0


def test_outrun_line_blocked(catalog):
    r = rules.validate_code("BUNDLE10", cart("UA-1377043", "UA-1386424", "UA-1384001"), catalog)
    line = _lines(r)["UA-1377043"]
    assert line["status"] == "blocked" and line["discount"] == 0 and line["line_total_usd"] is None
    assert r["totals"]["excludes_blocked_lines"] is True
    assert "UA-1377043" not in {g["sku_id"] for g in r["gm_check"]}


def test_blocked_anchor_does_not_qualify_bundle(catalog):
    # OutRun is an anchor but not sellable; Crossback alone is an add_on
    r = rules.validate_code("BUNDLE10", cart("UA-1377043", "UA-1386424"), catalog)
    assert r["valid"] is False and r["reason"] == "bundle_requires_anchor_and_add_on"


# --- BUNDLE10 eligibility ---------------------------------------------------
def test_bundle10_scenario6_heatgear_8_crossback_10_rival_0(catalog):
    r = rules.validate_code("BUNDLE10", cart("UA-1384001", "UA-1386424", "UA-1379757"), catalog)
    assert r["valid"] is True
    lines = _lines(r)
    assert lines["UA-1384001"]["discount_pct"] == 8     # anchor, B, capped by GM floor
    assert lines["UA-1386424"]["discount_pct"] == 10    # add_on, B
    assert lines["UA-1379757"]["discount_pct"] == 0     # add_on, C
    assert all(g["ok"] for g in r["gm_check"])
    rival = next(g for g in r["gm_check"] if g["sku_id"] == "UA-1379757")
    assert rival["below_floor_at_current_price"] is True and rival["discount"] == 0


def test_gm_check_ok_false_only_when_a_discount_breaks_floor(catalog):
    r = rules.validate_code("BUNDLE10", cart(*[s for s, p in catalog.items() if p["purchasable"]]), catalog)
    assert all(g["ok"] for g in r["gm_check"])


def test_bundle10_applies_to_b_anchor_too_not_only_add_on(catalog):
    # §4.4 as written: every B item in a qualifying bundle (widened from "B-tier add-on")
    assert catalog["UA-1388823"]["bundle_role"] == "anchor"
    r = rules.validate_code("BUNDLE10", cart("UA-1388823", "UA-1384672"), catalog)
    assert _lines(r)["UA-1388823"]["discount_pct"] == 10
    assert _lines(r)["UA-1384672"]["discount_pct"] == 10


@pytest.mark.parametrize("skus", [("UA-1384001",), ("UA-1384001", "UA-3026179"), ("UA-1386424", "UA-1384672")])
def test_bundle10_requires_anchor_and_add_on(catalog, skus):
    r = rules.validate_code("BUNDLE10", cart(*skus), catalog)
    assert r["valid"] is False and r["reason"] == "bundle_requires_anchor_and_add_on"
    assert all(l["discount"] == 0 for l in r["line_discounts"])


def test_bundle10_a_tier_gets_zero(catalog):
    r = rules.validate_code("BUNDLE10", cart("UA-6003983", "UA-1386424"), catalog)
    assert _lines(r)["UA-6003983"]["discount"] == 0
    assert _lines(r)["UA-1386424"]["discount_pct"] == 10


def test_bundle10_no_b_items(catalog):
    r = rules.validate_code("BUNDLE10", cart("UA-1382620", "UA-1326413"), catalog)   # A anchor + C add_on
    assert r["valid"] is False and r["reason"] == "no_b_tier_items_in_bundle"


def test_bundle10_line_amounts(catalog):
    r = rules.validate_code("BUNDLE10", cart("UA-1384001", "UA-1386424"), catalog)
    lines = _lines(r)
    assert lines["UA-1386424"]["unit_discount_usd"] == 3.80          # 10% of $38.00
    assert lines["UA-1384001"]["unit_discount_usd"] == 3.68          # 8% of $45.97
    assert r["totals"]["discount_usd"] == pytest.approx(7.48)


def test_every_allowed_discount_respects_gm_floor(catalog):
    priced = [s for s, p in catalog.items() if p["purchasable"]]
    for code in C.PROMO_TABLE:
        r = rules.validate_code(code, cart(*priced, fulfilment="bopis"), catalog)
        for g in r["gm_check"]:
            if g["discount"] > 0:
                assert g["gm_after"] >= C.GM_FLOOR


# --- SHIPFREE / PICKUP ------------------------------------------------------
def test_shipfree(catalog):
    ok = rules.validate_code("SHIPFREE", cart("UA-1382620"), catalog)
    assert ok["valid"] and ok["shipping"] == "free_standard" and ok["totals"]["discount_usd"] == 0
    no = rules.validate_code("SHIPFREE", cart("UA-1326413", "UA-1379757"), catalog)
    assert no["valid"] is False and no["reason"] == "requires_a_or_b_item"


def test_pickup(catalog):
    ok = rules.validate_code("PICKUP", cart("UA-1388823", fulfilment="bopis"), catalog)
    assert ok["valid"] and ok["points"] == C.PICKUP_POINTS and ok["points_status"] == "draft"
    assert ok["totals"]["discount_usd"] == 0
    no = rules.validate_code("PICKUP", cart("UA-1388823", fulfilment="dc_ship"), catalog)
    assert no["valid"] is False and no["points"] == 0


def test_no_code(catalog):
    r = rules.validate_code(None, cart("UA-1388823"), catalog)
    assert r["valid"] is False and r["reason"] == "no_code" and r["totals"]["total_usd"] == 100.0


def test_promo_label_present(catalog):
    assert rules.validate_code("BUNDLE10", cart("UA-1384001"), catalog)["label"] == C.PROMO_LABEL


def test_pickup_allowed_on_all_c_tier_bopis_cart(catalog):
    # Team decision 2026-11-29: points are not a price discount
    r = rules.validate_code("PICKUP", cart("UA-1326413", "UA-1379757", fulfilment="bopis"), catalog)
    assert r["valid"] and r["points"] == C.PICKUP_POINTS
    assert all(l["discount"] == 0 for l in r["line_discounts"])
    assert r["totals"]["discount_usd"] == 0


# --- PICKUP: once per order if at least one line is BOPIS (decision 2026-11-29) -----------------
def _lines_with(fulfilments):
    skus = ["UA-1388823", "UA-1384672", "UA-1326413"]
    return {"lines": [{"sku_id": s, "qty": 2, "fulfilment": f} for s, f in zip(skus, fulfilments)]}


def test_pickup_one_bopis_line_is_enough_and_awarded_once(catalog):
    r = rules.validate_code("PICKUP", _lines_with(["bopis", "dc_ship", "ship_from_store"]), catalog)
    assert r["valid"] and r["points"] == C.PICKUP_POINTS          # once per order, not per line or per unit
    r2 = rules.validate_code("PICKUP", _lines_with(["bopis", "bopis", "bopis"]), catalog)
    assert r2["points"] == C.PICKUP_POINTS


def test_pickup_no_bopis_line_rejected(catalog):
    r = rules.validate_code("PICKUP", _lines_with(["dc_ship", "ship_from_store", "dc_ship"]), catalog)
    assert r["valid"] is False and r["reason"] == "requires_bopis_fulfilment" and r["points"] == 0


def test_pickup_bopis_on_blocked_line_does_not_count(catalog):
    c = {"lines": [{"sku_id": "UA-1377043", "fulfilment": "bopis"}, {"sku_id": "UA-1326413", "fulfilment": "dc_ship"}]}
    assert rules.validate_code("PICKUP", c, catalog)["valid"] is False
