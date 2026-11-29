"""Agent tools (§5.3): contract names/schemas and privacy enforced in code."""
import json

from backend import audit, tools
from backend import constants as C


def ctx():
    return tools.ToolContext(session_id="sess-tools", turn_id="turn_x", context_sku="UA-1375127")


def run(name, **args):
    return tools.execute(name, json.dumps(args), ctx())


def _walk_keys(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k
            yield from _walk_keys(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk_keys(v)


def test_tool_names_are_the_contract():
    # generate_tryon: 7th tool, contract change approved 2026-11-29 (docs/agent_interface.md)
    assert tools.TOOL_NAMES == ["search_catalog", "get_product", "check_stock", "validate_code", "fit_advice", "escalate",
                                "generate_tryon"]
    for t in tools.TOOL_SPECS:
        assert t["strict"] is True and t["parameters"]["additionalProperties"] is False
        assert set(t["parameters"]["required"]) == set(t["parameters"]["properties"])   # strict mode


FORBIDDEN_KEYS = {"margin", "margin_tier", "modeled_gm_at_current_price_pct", "promo_stack_risk", "data_quality_issues",
                  "data_quality_score", "stock", "units", "SIMULATED_store_stock", "derived", "source_url", "seo_title",
                  "meta_description", "schema_org", "fit_sizing", "size_risk_score", "return_risk_tier", "omnichannel",
                  "human_review_status"}


def test_get_product_is_grounded_view_only(catalog):
    for sku in catalog:
        r = run("get_product", sku_id=sku)
        assert not set(_walk_keys(r)) & FORBIDDEN_KEYS, sku
        assert set(r["governance"]) == {"verified_claims", "prohibited_claims", "escalation_triggers"}
        # contract change approved 2026-11-29
        assert {"colors", "rating", "review_count", "length_options", "width_options"} <= set(r)


def test_get_product_widened_fields_match_pim(catalog):
    for sku, p in catalog.items():
        r = run("get_product", sku_id=sku)
        assert r["colors"] == [{"code": c["code"], "name": c["name"]} for c in p["variants"]["colors"]]
        assert r["length_options"] == p["fit_sizing"]["length_options"]
        assert r["width_options"] == p["fit_sizing"]["width_options"]
    assert run("get_product", sku_id="UA-3026179")["width_options"] == ["regular", "wide_D"]
    assert run("get_product", sku_id="UA-1366072")["rating"] == 4.7


def test_no_reviews_means_null_rating_never_zero_stars():
    for sku in ("UA-1375127", "UA-1377043"):          # Swacket: 0 reviews (rating 0.0 in PIM); OutRun: none
        r = run("get_product", sku_id=sku)
        assert r["rating"] is None and r["review_count"] == 0
        assert any("No reviews yet" in n for n in r["data_notes"])


def test_unnamed_colours_flagged_not_invented():
    r = run("get_product", sku_id="UA-1382620")          # Launch: 11 of 12 codes unnamed
    assert sum(c["name"] is None for c in r["colors"]) == 11
    assert any("name not published" in n for n in r["data_notes"])


def test_get_product_outrun_has_no_price_and_a_note():
    r = run("get_product", sku_id="UA-1377043")
    assert r["price"] is None and r["purchasable"] is False and "merchandising" in r["price_note"]


def test_check_stock_has_no_unit_counts_and_is_simulated(catalog):
    for sku in catalog:
        r = run("check_stock", sku_id=sku)
        assert "units" not in set(_walk_keys(r))
        assert r["simulated"] is True and all(s["simulated"] for s in r["stores"])
    r = run("check_stock", sku_id="UA-1366072")
    assert {s["status"] for s in r["stores"]} == {"limited", "none"}


def test_validate_code_strips_gm_check():
    r = run("validate_code", code="BUNDLE10", cart={"lines": [{"sku_id": "UA-1384001", "qty": 1, "fulfilment": None},
                                                             {"sku_id": "UA-1386424", "qty": 1, "fulfilment": None}],
                                                   "fulfilment": None})
    assert "gm_check" not in r and r["valid"]
    assert {l["sku_id"]: l["discount_pct"] for l in r["line_discounts"]} == {"UA-1384001": 8, "UA-1386424": 10}


def test_search_catalog_null_filters_ignored():
    r = run("search_catalog", gender=None, category=None, activity="running", climate=None, fit_class=None,
            water_protection=None, width=None, max_price=None)
    assert "UA-1386424" not in {x["sku_id"] for x in r} and all(set(x) == {"sku_id", "name", "price"} for x in r)


def test_fit_advice_tool():
    assert run("fit_advice", sku_id="UA-3026179")["handoff"] is True


def test_escalate_creates_ticket():
    r = run("escalate", queue="merchandising", reason="missing price")
    assert r["queue"] == "merchandising" and r["ticket_id"].startswith("T-")
    assert audit.list_tickets()[0]["source"] == "agent"


def test_bad_input_returns_error_not_exception():
    assert run("get_product", sku_id="UA-0000000")["error"] == "unknown_sku"
    assert tools.execute("get_product", "{not json", ctx())["error"] == "bad_arguments"
    assert tools.execute("delete_everything", "{}", ctx())["error"] == "unknown_tool"
    assert run("escalate", queue="sales", reason="x")["error"] == "unknown_queue"



def test_search_catalog_width_filter():
    """Contract change approved 2026-11-29: width (exact option, or 'wide' = any wide_* option)."""
    args = dict(gender=None, category=None, activity=None, climate=None, fit_class=None, water_protection=None,
                max_price=None)
    assert {x["sku_id"] for x in run("search_catalog", width="wide", **args)} == {"UA-3026175", "UA-3026179"}
    assert [x["sku_id"] for x in run("search_catalog", width="wide_D", **args)] == ["UA-3026179"]
    assert {x["sku_id"] for x in run("search_catalog", width="regular", **args)} == {"UA-3026175", "UA-3026179", "UA-3027523"}
    assert run("search_catalog", width="extra_wide", **args) == []
