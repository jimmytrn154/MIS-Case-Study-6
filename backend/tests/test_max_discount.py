"""§4.2–4.3: max_discount expected table and GM-floor property test."""
import pytest

from backend import constants as C
from backend import rules


@pytest.mark.parametrize("row", C.EXPECTED_MAX_DISCOUNT, ids=lambda r: r["sku_id"])
def test_expected_table(catalog, row):
    m = rules.max_discount(row["sku_id"], catalog)
    assert m["status"] == "ok"
    assert m["tier"] == "B_watch"
    assert round(m["gm_current"] * 100, 1) == row["gm_current_pct"]
    assert m["max_discount_pct"] == row["max_discount_pct"]
    assert round(m["gm_after"] * 100, 1) == row["gm_after_pct"]


def test_heatgear_capped_at_8(catalog):
    assert rules.max_discount("UA-1384001", catalog)["max_discount_pct"] == 8


def test_table_covers_all_b_tier(catalog):
    b = {s for s, p in catalog.items() if p["margin"]["margin_tier"] == "B_watch"}
    assert b == {r["sku_id"] for r in C.EXPECTED_MAX_DISCOUNT}


@pytest.mark.parametrize("tier", ["A_protect", "C_erosion"])
def test_a_and_c_get_zero(catalog, tier):
    for s, p in catalog.items():
        if p["margin"]["margin_tier"] == tier:
            m = rules.max_discount(s, catalog)
            assert m["status"] == "ok" and m["max_discount"] == 0 and m["max_discount_pct"] == 0


def test_unverified_blocked(catalog):
    m = rules.max_discount("UA-1377043", catalog)
    assert m["status"] == "blocked"
    assert m["max_discount"] == 0 and m["gm_after"] is None


def test_gm_after_formula():
    assert rules.gm_after(0.455, 0.10) == pytest.approx(1 - 0.545 / 0.90)
    assert rules.gm_after(0.455, 0.0) == pytest.approx(0.455)
    with pytest.raises(ValueError):
        rules.gm_after(0.4, 1.0)


def test_property_gm_floor_never_broken(catalog):
    """For all 14 priced SKUs and every whole-percent discount the engine allows, gm_after >= GM_FLOOR."""
    priced = [s for s, p in catalog.items() if p["price"] is not None]
    assert len(priced) == 14
    for s in priced:
        m = rules.max_discount(s, catalog)
        for pct in range(0, m["max_discount_pct"] + 1):
            if pct == 0 and m["max_discount_pct"] == 0:
                continue   # no discount allowed: nothing to check (C items already sit below the floor)
            assert rules.gm_after(m["gm_current"], pct / 100) >= C.GM_FLOOR, (s, pct)


def test_one_more_percent_would_break_floor_for_heatgear(catalog):
    m = rules.max_discount("UA-1384001", catalog)
    assert rules.gm_after(m["gm_current"], (m["max_discount_pct"] + 1) / 100) < C.GM_FLOOR
