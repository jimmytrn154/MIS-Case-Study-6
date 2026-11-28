"""§4.6 route."""
import re

from backend import constants as C
from backend import rules

from .conftest import cart

DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}|\b(today|tomorrow|monday|tuesday|wednesday|thursday|friday|"
                     r"saturday|sunday|guarantee\w*|business days?)\b", re.I)


def _walk(obj, path=""):
    if isinstance(obj, dict):
        yield path, obj
        for k, v in obj.items():
            yield from _walk(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _walk(v, f"{path}[{i}]")
    else:
        yield path, obj


def _all_skus_route(catalog, **kw):
    return rules.route(cart(*catalog), catalog=catalog, **kw)


def _line(catalog, sku, **kw):
    return rules.route(cart(sku), catalog=catalog, **kw)["lines"][0]


def test_simulated_true_on_every_stock_figure(catalog):
    r = _all_skus_route(catalog)
    assert r["simulated"] is True
    n = 0
    for path, node in _walk(r):
        if isinstance(node, dict) and "units" in node:
            assert node.get("simulated") is True, path
            n += 1
    assert n > 0


def test_no_dates_anywhere(catalog):
    for pref in (None, "bopis", "ship_from_store", "dc_ship"):
        r = _all_skus_route(catalog, preferred=pref)
        for path, node in _walk(r):
            if isinstance(node, dict):
                assert not any(re.search(r"date|eta|deliver_by", k, re.I) for k in node), path
            elif isinstance(node, str):
                assert not DATE_RE.search(node), (path, node)


def test_safety_stock(catalog):
    assert rules.stock_status(0) == "none"
    assert rules.stock_status(1) == "limited"
    assert rules.stock_status(C.SAFETY_STOCK) == "available"
    # ColdGear Mock: BH-01 has 1 unit -> limited, never offered/auto-selected for store pickup
    l = _line(catalog, "UA-1366072")
    bh = next(r for r in l["store_stock"] if r["store_id"] == "BH-01")
    assert bh["status"] == "limited" and bh["message"] == "limited, check with store"
    assert l["offered"] == ["dc_ship"] and l["selected"] == "dc_ship"


def test_one_unit_store_never_selected(catalog):
    r = _all_skus_route(catalog)
    for l in r["lines"]:
        for o in l["options"]:
            for s in o.get("stores", []):
                assert s["units"] >= C.SAFETY_STOCK
        if l["selected_store"]:
            assert l["selected_store"]["units"] >= C.SAFETY_STOCK


def test_tech20_dc_only(catalog):
    l = _line(catalog, "UA-1326413")
    assert l["offered"] == ["dc_ship"] and l["selected"] == "dc_ship"


def test_unstoppable_bopis_at_brand_house(catalog):
    l = _line(catalog, "UA-1388823")
    assert "bopis" in l["offered"]
    assert l["selected"] == "bopis"
    assert l["selected_store"]["store_id"] == "BH-01" and l["selected_store"]["units"] == 8


def test_hustle_ship_from_store_offered_and_preferable(catalog):
    l = _line(catalog, "UA-1384672")
    assert "ship_from_store" in l["offered"]
    sfs = next(o for o in l["options"] if o["type"] == "ship_from_store")
    assert [s["store_id"] for s in sfs["stores"]] == ["FH-02"]
    pref = _line(catalog, "UA-1384672", preferred="ship_from_store")   # scenario 4
    assert pref["selected"] == "ship_from_store" and pref["selection"] == "preferred"
    assert pref["selected_store"]["store_id"] == "FH-02"


def test_swacket_bopis_eligible(catalog):
    l = _line(catalog, "UA-1375127")
    assert "bopis" in l["offered"]
    assert "ship_from_store" not in l["offered"]


def test_outrun_notify_me_only(catalog):
    l = _line(catalog, "UA-1377043")
    assert l["offered"] == ["notify_me"] and l["selected"] == "notify_me"


def test_dc_always_available_for_purchasable(catalog):
    for l in _all_skus_route(catalog)["lines"]:
        if l["purchasable"]:
            assert "dc_ship" in l["offered"]


def test_auto_select_order(catalog):
    for l in _all_skus_route(catalog)["lines"]:
        if l["purchasable"]:
            expected = next(o for o in C.ROUTE_AUTO_SELECT_ORDER if o in l["offered"])
            assert l["selected"] == expected and l["selection"] == "auto"


def test_preferred_not_offered_falls_back(catalog):
    l = _line(catalog, "UA-1326413", preferred="bopis")
    assert l["selected"] == "dc_ship" and l["selection"] == "auto"


def test_preferred_per_sku_dict(catalog):
    r = rules.route(cart("UA-1388823", "UA-1384672"), preferred={"UA-1384672": "ship_from_store"}, catalog=catalog)
    sel = {l["sku_id"]: l["selected"] for l in r["lines"]}
    assert sel == {"UA-1388823": "bopis", "UA-1384672": "ship_from_store"}


def test_qty_above_store_units_not_fillable(catalog):
    l = rules.route({"lines": [{"sku_id": "UA-1388823", "qty": 9}]}, catalog=catalog)["lines"][0]
    assert l["offered"] == ["dc_ship"]


def test_medium_split_risk_consolidates_to_one_store(catalog):
    # Charged Assert W alone would pick BH-01 (8 units); Hustle can only come from FH-02.
    alone = _line(catalog, "UA-3026179")
    assert alone["selected_store"]["store_id"] == "BH-01"
    r = rules.route(cart("UA-3026179", "UA-1384672"), catalog=catalog)
    assert r["consolidation"]["applied"] is True and r["consolidation"]["store_id"] == "FH-02"
    assert {l["selected_store"]["store_id"] for l in r["lines"]} == {"FH-02"}


def test_low_split_risk_lines_not_forced_together(catalog):
    r = rules.route(cart("UA-1388823", "UA-1384672"), catalog=catalog)   # low + medium
    assert r["consolidation"]["applied"] is False
