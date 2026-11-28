"""Failing-mode cart (legacy WARMUP) — Section 1.3: stacked only on the 2 observed footwear styles."""
import pytest

from backend import constants as C
from backend import legacy, rules

SCEN6_FAILING = ["UA-1384001", "UA-1386424", "UA-1379757", "UA-3026175", "UA-3027523"]


def _q(skus, code, catalog):
    return legacy.quote([{"sku_id": s, "qty": 1} for s in skus], code, catalog)


def test_warmup_only_on_observed_styles(catalog):
    q = _q(SCEN6_FAILING, "WARMUP", catalog)
    pct = {l["sku_id"]: l["extra_pct"] for l in q["lines"]}
    assert pct == {"UA-1384001": 0, "UA-1386424": 0, "UA-1379757": 0, "UA-3026175": 0.40, "UA-3027523": 0.40}
    assert q["status"] == "applied"


def test_leak_uses_rules_gm_after(catalog):
    q = _q(SCEN6_FAILING, "warmup", catalog)
    leak = {r["sku_id"]: r for r in q["legacy_leak"]}
    assert set(leak) == {"UA-3026175", "UA-3027523"}
    for s, r in leak.items():
        assert r["gm_after"] == pytest.approx(rules.gm_after(catalog[s]["margin"]["modeled_gm_at_current_price_pct"] / 100, 0.40))
        assert r["below_floor"] is True
    assert round(leak["UA-3026175"]["gm_after"] * 100, 1) == -15.5
    assert round(leak["UA-3027523"]["gm_after"] * 100, 1) == -1.0


def test_no_gm_check_or_bundle_logic_in_failing(catalog):
    q = _q(SCEN6_FAILING, "BUNDLE10", catalog)
    assert q["status"] == "invalid_code" and q["totals"]["discount_usd"] == 0
    assert "gm_check" not in q and q["legacy_leak"] == []


def test_warmup_no_effect_without_observed_styles(catalog):
    q = _q(["UA-1384001", "UA-1386424", "UA-1379757"], "WARMUP", catalog)
    assert q["status"] == "no_eligible_items" and q["totals"]["discount_usd"] == 0


def test_outrun_accepted_with_blank_price_in_failing(catalog):
    q = _q(["UA-1377043"], None, catalog)
    assert q["lines"][0]["unit_price"] is None and q["totals"]["has_blank_price_lines"] is True


def test_legacy_pct_is_a_constant():
    assert C.LEGACY_WARMUP_PCT == 0.40
