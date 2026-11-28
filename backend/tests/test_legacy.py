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


def test_outrun_failing_bag_price_unavailable_and_blank_total(catalog):
    q = _q(["UA-1377043", "UA-1326413"], None, catalog)
    out = {l["sku_id"]: l for l in q["lines"]}
    assert out["UA-1377043"]["price_label"] == "Price unavailable" and out["UA-1377043"]["line_total_usd"] is None
    assert q["totals"]["total_usd"] is None and q["totals"]["subtotal_usd"] is None   # never $0.00


def test_failing_total_present_without_blank_lines(catalog):
    assert _q(["UA-1326413"], None, catalog)["totals"]["total_usd"] == 21.0


# --- Failing content: only what the live page showed ---------------------------------------
def test_failing_payload_has_no_ai_generated_fields(catalog):
    for sku, p in catalog.items():
        out = legacy.strip_ai_fields(p)
        assert "seo" not in out, sku
        assert "seo_title" in p["seo"]          # source data untouched


def test_failing_bullets_exclude_qa_only_claims(catalog):
    for sku, p in catalog.items():
        c = legacy.failing_view(sku, p)["content"]
        bullets = [b["value"] for b in c["feature_bullets"]]
        assert not any("Q&A" in b for b in bullets), sku
        for f in c["qa_only_fields"]:
            assert f not in [b["pim_field"] for b in c["feature_bullets"]]
    hustle = legacy.failing_view("UA-1384672", catalog["UA-1384672"])["content"]
    assert "weight 19.4 oz (Q&A only)" in [q["a"] for q in hustle["qa"]]


def test_failing_content_values_resolve_to_pim(catalog):
    for sku, p in catalog.items():
        c = legacy.failing_view(sku, p)["content"]
        for item in c["feature_bullets"]:
            assert legacy.resolve_path(p, item["pim_field"]) == item["value"]
        for item in c["qa"]:
            assert not item["pim_field"].startswith("seo.")
            assert item["a"] == legacy.resolve_path(p, item["pim_field"])


def test_failing_qa_is_only_the_f4_facts(catalog):
    qa = {s: [q["pim_field"] for q in legacy.failing_view(s, p)["content"]["qa"]] for s, p in catalog.items()}
    assert {s: f for s, f in qa.items() if f} == {
        "UA-1384672": ["governance.verified_claims[4]"],      # Hustle weight
        "UA-1384001": ["governance.verified_claims[6]"],      # HeatGear no UPF
        "UA-3026175": ["governance.data_quality_issues[1]"],  # Charged Assert M not slip-resistant
        "UA-3026179": ["governance.data_quality_issues[2]"],  # Charged Assert W not slip-resistant
    }   # Unstoppable inseam: value only exists in seo.faq (P3 LLM) -> not shown, TODO(member1)
