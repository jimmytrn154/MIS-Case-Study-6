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
    assert tools.TOOL_NAMES == ["search_catalog", "get_product", "check_stock", "validate_code", "fit_advice", "escalate"]
    for t in tools.TOOL_SPECS:
        assert t["strict"] is True and t["parameters"]["additionalProperties"] is False
        assert set(t["parameters"]["required"]) == set(t["parameters"]["properties"])   # strict mode


def test_get_product_is_grounded_view_only(catalog):
    for sku in catalog:
        r = run("get_product", sku_id=sku)
        keys = set(_walk_keys(r))
        assert not keys & {"margin", "modeled_gm_at_current_price_pct", "data_quality_issues", "stock", "derived",
                           "source_url", "seo_title", "meta_description", "schema_org", "fit_sizing"}, sku
        assert set(r["governance"]) == {"verified_claims", "prohibited_claims", "escalation_triggers"}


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
            water_protection=None, max_price=None)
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
