"""observed_failures.json: every entry cited, nothing invented, counts consistent with Section 1.3."""
import pytest

from backend import constants as C
from backend import legacy


@pytest.fixture(scope="module")
def of():
    return legacy.observed_failures()


ALLOWED_DOC_PREFIXES = ("Section 1.2", "Section 1.3", "Section 3.1", "Section 3.3", "PIM ")


def _check_sources(sources):
    assert sources, "missing sources"
    for s in sources:
        assert s["doc"].startswith(ALLOWED_DOC_PREFIXES), s
        assert s["quote"].strip(), s


def test_meta_cites_member1_doc(of):
    assert of["_meta"]["source_doc"] == C.MEMBER1_DOC_CITATION
    assert of["_meta"]["observed_on"] == "2026-11-16"


def test_every_friction_and_sku_entry_cites_a_source(of):
    assert [f["id"] for f in of["frictions"]] == [f"F{i}" for i in range(1, 9)]
    for f in of["frictions"]:
        assert any(s["doc"] == "Section 1.3" for s in f["sources"]), f["id"]
        _check_sources(f["sources"])
        for e in f["skus"]:
            _check_sources(e["sources"])
    for n in of["catalog_notes"]:
        _check_sources(n["sources"])
    for d in of["duplicate_cards"]:
        _check_sources(d["sources"])


def test_all_skus_exist(of, catalog):
    for f in of["frictions"]:
        for e in f["skus"]:
            assert e["sku_id"] in catalog


def test_pim_quotes_are_verbatim(of, catalog):
    """A 'PIM <sku> governance.data_quality_issues' quote must be an exact issue string."""
    for f in of["frictions"]:
        for e in f["skus"]:
            for s in e["sources"]:
                if s["doc"].endswith("governance.data_quality_issues"):
                    sku = s["doc"].split()[1]
                    assert s["quote"] in catalog[sku]["governance"]["data_quality_issues"], (f["id"], s)


def _render_skus(of, fid, key):
    f = next(x for x in of["frictions"] if x["id"] == fid)
    return {e["sku_id"] for e in f["skus"] if e["render"].get(key)}


def test_f1_out_of_stock_only_on_source_named_skus(of):
    assert _render_skus(of, "F1", "out_of_stock_all_colours") == {"UA-1326413", "UA-3026179"}
    f1 = next(x for x in of["frictions"] if x["id"] == "F1")
    assert "TODO(member1)" in f1["todo"]


def test_f3_fit_conflict_skus_match_pim(of, catalog):
    f3 = next(x for x in of["frictions"] if x["id"] == "F3")
    assert {e["sku_id"] for e in f3["skus"]} == {s for s, p in catalog.items() if p["fit_sizing"]["fit_conflict"]}
    assert len(f3["skus"]) == 4   # Section 1.3: "4 of 15 pages"


def test_f6_nine_truncated_lists_match_pim(of, catalog):
    truncated = _render_skus(of, "F6", "colours_behind_show_more")
    assert len(truncated) == 9   # Section 1.3: "9 of 15"
    assert truncated == {s for s, p in catalog.items() if p["variants"]["color_list_complete"] is False}


def test_f7_counts(of):
    assert _render_skus(of, "F7", "legacy_warmup") == set(C.LEGACY_WARMUP_OBSERVED_SKUS) == {"UA-3026175", "UA-3027523"}
    assert _render_skus(of, "F7", "sale_tag_no_price") == set(C.SALE_TAG_NO_PRICE_SKUS)   # "3 styles"
    f7 = next(x for x in of["frictions"] if x["id"] == "F7")
    pending = {e["sku_id"] for e in f7["skus"] if e.get("pending_confirmation")}
    assert pending == set(C.SALE_TAG_PENDING_CONFIRMATION_SKUS)


def test_f2_only_outrun_and_f8_duplicate(of):
    assert _render_skus(of, "F2", "price_blank") == {"UA-1377043"}
    (dup,) = of["duplicate_cards"]
    assert dup["style_id"] == "1383559" and dup["price"] is None and dup["duplicate_of"] == "UA-1384001"


def test_qa_only_fields_resolve_to_pim_text(catalog):
    for sku in ("UA-1384672", "UA-1384001", "UA-3026175", "UA-3026179"):
        qa = legacy.failing_view(sku, catalog[sku])["render"]["qa_only"]
        assert qa and all(isinstance(x["value"], (str, dict)) and x["value"] for x in qa)


def test_hidden_colour_counts_quoted(of):
    f6 = next(x for x in of["frictions"] if x["id"] == "F6")
    counts = {e["sku_id"]: e["render"]["hidden_colour_count"] for e in f6["skus"] if "hidden_colour_count" in e["render"]}
    assert counts == {"UA-1366072": 8, "UA-1386424": 5}


def test_no_seo_field_referenced_anywhere(of):
    import json as _json
    assert '"seo.' not in _json.dumps(of)
    f4 = next(x for x in of["frictions"] if x["id"] == "F4")
    unstoppable = next(e for e in f4["skus"] if e["sku_id"] == "UA-1388823")
    assert unstoppable["render"] == {} and "TODO(member1)" in unstoppable["todo"]
