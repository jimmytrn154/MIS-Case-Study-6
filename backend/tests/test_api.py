"""HTTP API for M2, including the backend half of scenarios 1-6 and 8."""
import pytest
from fastapi.testclient import TestClient

from backend.app import app

# TODO: switch the test client to httpx2 (StarletteDeprecationWarning); left as-is per repo owner, 2026-11-29.


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _walk(o):
    if isinstance(o, dict):
        yield o
        for v in o.values():
            yield from _walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk(v)


def _units_always_simulated(payload):
    for d in _walk(payload):
        if "units" in d:
            assert d.get("simulated") is True, d


def test_products_both_modes_15(client):
    t = client.get("/api/products?mode=turnaround").json()
    f = client.get("/api/products?mode=failing").json()
    assert len(t["items"]) == 15 and len(f["items"]) == 15
    assert len(f["duplicate_cards"]) == 1 and f["catalog_notes"]
    _units_always_simulated(t)
    _units_always_simulated(f)


def test_turnaround_filters_running_excludes_crossback(client):   # scenario 7 (filter half)
    r = client.get("/api/products?mode=turnaround&activity=running").json()
    skus = {p["sku_id"] for p in r["items"]}
    assert "UA-1386424" not in skus and "UA-3026175" in skus


def test_turnaround_max_price_excludes_unpriced(client):
    r = client.get("/api/products?mode=turnaround&max_price=1000").json()
    assert "UA-1377043" not in {p["sku_id"] for p in r["items"]}


def test_failing_keyword_search(client):
    r = client.get("/api/products?mode=failing&q=heatgear").json()
    assert {p["sku_id"] for p in r["items"]} == {"UA-1384001", "UA-6003983"}
    assert r["duplicate_cards"][0]["style_id"] == "1383559"


def test_turnaround_offer_badge(client):
    p = client.get("/api/products/UA-1384001").json()
    assert p["offer"]["bundle10_max_pct"] == 8
    assert client.get("/api/products/UA-1386424").json()["colours_not_published"]["count"] == 5


def test_unknown_sku_404(client):
    assert client.get("/api/products/UA-0000000").status_code == 404
    assert client.post("/api/fit/UA-0000000").status_code == 404


# --- scenarios -------------------------------------------------------------
def test_scenario1_fit_rescue(client):
    r = client.post("/api/fit/UA-1366072").json()
    assert r["handoff"] is True and r["handoff_queue"] == "fit_specialist" and r["fit_confidence"] == 0.74


def test_scenario2_wide_sizing(client):
    r = client.post("/api/fit/UA-3026179").json()
    assert r["size_advice"] == "consider_half_size_up" and "wide_D" in r["width_options"]


def test_scenario3_store_rescue(client):
    r = client.post("/api/route", json={"lines": [{"sku_id": "UA-1388823"}]}).json()
    l = r["lines"][0]
    assert l["selected"] == "bopis" and l["selected_store"]["store_id"] == "BH-01"
    assert l["selected_store"]["units"] == 8 and l["selected_store"]["simulated"] is True


def test_scenario4_ship_from_store(client):
    r = client.post("/api/route", json={"lines": [{"sku_id": "UA-1384672"}],
                                        "preferred": {"UA-1384672": "ship_from_store"}}).json()
    l = r["lines"][0]
    assert l["selected"] == "ship_from_store" and l["selected_store"]["store_id"] == "FH-02"


def test_scenario5_no_store_stock(client):
    r = client.post("/api/route", json={"lines": [{"sku_id": "UA-1326413"}]}).json()
    assert r["lines"][0]["offered"] == ["dc_ship"]
    _units_always_simulated(r)


def test_scenario6_turnaround_margin_gate(client):
    r = client.post("/api/cart/quote", json={"lines": [{"sku_id": s} for s in ("UA-1384001", "UA-1386424", "UA-1379757")],
                                             "code": "BUNDLE10", "mode": "turnaround"}).json()
    pct = {l["sku_id"]: l["discount_pct"] for l in r["line_discounts"]}
    assert pct == {"UA-1384001": 8, "UA-1386424": 10, "UA-1379757": 0}


def test_scenario6_failing_warmup_leak(client):
    skus = ["UA-1384001", "UA-1386424", "UA-1379757", "UA-3026175", "UA-3027523"]
    r = client.post("/api/cart/quote", json={"lines": [{"sku_id": s} for s in skus],
                                             "code": "WARMUP", "mode": "failing"}).json()
    assert {x["sku_id"] for x in r["legacy_leak"]} == {"UA-3026175", "UA-3027523"}
    assert "gm_check" not in r


def test_scenario8_outrun_blocked_in_turnaround(client):
    p = client.get("/api/products/UA-1377043").json()
    assert p["purchasable"] is False and p["price"] is None
    q = client.post("/api/cart/quote", json={"lines": [{"sku_id": "UA-1377043"}], "mode": "turnaround"}).json()
    assert q["line_discounts"][0]["status"] == "blocked"
    r = client.post("/api/route", json={"lines": [{"sku_id": "UA-1377043"}]}).json()
    assert r["lines"][0]["offered"] == ["notify_me"]


def test_scenario8_outrun_failing_blank_price_add_to_cart(client):
    p = client.get("/api/products/UA-1377043?mode=failing").json()
    assert p["failing"]["render"]["price_blank"] and p["failing"]["render"]["add_to_cart_enabled"]


def test_images_manifest_absent_is_empty(client):
    r = client.get("/api/images/manifest").json()
    assert r["images"] == [] or r["present"] is True


def _all_keys_and_fields(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k
            if k == "pim_field":
                yield v
            yield from _all_keys_and_fields(v)
    elif isinstance(o, list):
        for v in o:
            yield from _all_keys_and_fields(v)


def test_failing_api_never_ships_any_seo_field(client):
    """seo.* is Member 1's P3 LLM output: no part of it may reach Failing mode (decision 2026-11-29)."""
    payloads = [client.get("/api/products?mode=failing").json()]
    payloads += [client.get(f"/api/products/{p['sku_id']}?mode=failing").json() for p in payloads[0]["items"]]
    for payload in payloads:
        found = list(_all_keys_and_fields(payload))
        assert "seo" not in found
        assert not [f for f in found if isinstance(f, str) and f.startswith("seo.")]
    t = client.get("/api/products/UA-1375127").json()
    assert "seo_title" in t["seo"]          # Turnaround keeps them (JSON-LD arrives in M6)


def test_quote_accepts_per_line_fulfilment(client):
    r = client.post("/api/cart/quote", json={"mode": "turnaround", "code": "PICKUP",
                                             "lines": [{"sku_id": "UA-1388823", "fulfilment": "bopis"},
                                                       {"sku_id": "UA-1326413", "fulfilment": "dc_ship"}]}).json()
    assert r["valid"] and r["points"] == 100


# --- M3 routes ----------------------------------------------------------------
from backend import app as app_module  # noqa: E402
from backend.llm import FakeLLM  # noqa: E402


@pytest.fixture
def fake_llm():
    fake = FakeLLM([
        {"tool_calls": [("get_product", {"sku_id": "UA-1375127"})]},
        {"output": {"answer": "The Swacket is water-resistant, not waterproof.", "skus": ["UA-1375127"],
                    "confidence": 0.9, "escalate": None,
                    "cited_fields": [{"sku_id": "UA-1375127", "field": "performance.water_protection"}]}},
    ])
    app_module.set_llm(fake)
    yield fake
    app_module.set_llm(None)


def test_chat_turn_and_audit_timeline(client, fake_llm):
    r = client.post("/api/chat", json={"session_id": "sess-api-0001", "message": "Is the Swacket waterproof?",
                                       "context_sku": "UA-1375127"}).json()
    assert r["output"]["answer"].endswith("not waterproof.") and r["cost_usd"] > 0
    tl = client.get(f"/api/audit?turn_id={r['turn_id']}").json()["events"]
    assert [e["kind"] for e in tl][0] == "user_msg" and tl[-1]["kind"] == "final"
    summary = client.get("/api/audit").json()
    assert summary["turns"][0]["turn_id"] == r["turn_id"] and summary["cost"]["turns"] == 1


def test_chat_refused_in_failing_mode(client, fake_llm):
    r = client.post("/api/chat", json={"session_id": "sess-api-0001", "message": "hi", "mode": "failing"})
    assert r.status_code == 409 and fake_llm.calls == []


def test_killswitch_endpoint_and_status(client, fake_llm):
    assert client.post("/api/admin/killswitch", json={"on": True}).json() == {"killswitch": True}
    st = client.get("/api/admin/status?session_id=sess-api-0001").json()
    assert st["killswitch"] is True and st["caps"]["session_cap_usd"] == 0.5 and st["caps"]["daily_cap_usd"] == 5.0
    r = client.post("/api/chat", json={"session_id": "sess-api-0001", "message": "hi"}).json()
    assert r["output"]["answer"].startswith("AI assistant paused") and fake_llm.calls == []
    client.post("/api/admin/killswitch", json={"on": False})


def test_escalate_endpoint_for_buttons(client):
    r = client.post("/api/escalate", json={"queue": "fit_specialist", "reason": "Shopper asked for a fit specialist",
                                           "sku_id": "UA-1366072", "session_id": "sess-api-0001"}).json()
    assert r["queue"] == "fit_specialist" and r["ticket_id"].startswith("T-")
    assert client.post("/api/escalate", json={"queue": "sales", "reason": "x"}).status_code == 422
    assert client.post("/api/escalate", json={"queue": "merchandising", "reason": "x", "sku_id": "UA-0"}).status_code == 404


def test_admin_reload(client):
    assert "prompts/agent_prompt.md" in client.post("/api/admin/reload").json()["reloaded"]


# --- M6 ------------------------------------------------------------------------
def test_jsonld_endpoint(client):
    ld = client.get("/api/products/UA-1375127/jsonld").json()
    assert ld["@type"] == "Product" and "availability" not in ld["offers"]
    assert client.get("/api/products/UA-1375127/jsonld?mode=failing").status_code == 404
    assert "offers" not in client.get("/api/products/UA-1377043/jsonld").json()


def test_nl_search_endpoint_and_status_split(client):
    fake = FakeLLM([{"output": {"filters": [{"field": "category", "value": "footwear", "query_phrase": "shoes"}],
                                "max_price": None, "unmapped": []}}], model="gpt-6-luna")
    app_module.set_nl_llm(fake)
    try:
        r = client.post("/api/search/nl", json={"query": "shoes", "session_id": "nl-api-session"}).json()
    finally:
        app_module.set_nl_llm(None)
    assert {x["sku_id"] for x in r["results"]} == {"UA-3026175", "UA-3026179", "UA-3027523"}
    st = client.get("/api/admin/status?session_id=nl-api-session").json()
    assert st["spend_split"]["session"]["nl_search_usd"] > 0 and st["nl_search_model"] == "gpt-6-luna"
    assert client.get("/api/audit").json()["nl_cost"]["queries"] == 1


def test_turnaround_keyword_q(client):
    r = client.get("/api/products?mode=turnaround&q=swacket").json()
    assert [p["sku_id"] for p in r["items"]] == ["UA-1375127"]
