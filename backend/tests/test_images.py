"""images_manifest.json (CLAUDE.md §9): validator rules + the team's current manifest."""
import json

import pytest
from PIL import Image

from backend import validate_images as V


@pytest.fixture
def tiny_dir(tmp_path):
    Image.new("RGB", (800, 900), "white").save(tmp_path / "UA-1375127_main.png")
    Image.new("RGB", (800, 900), "white").save(tmp_path / "UA-1326413_001.jpg", format="PNG")   # wrong extension
    return tmp_path


def entry(**kw):
    e = {"sku_id": "UA-1375127", "color_code": None, "file": "UA-1375127_main.png", "use": ["catalog", "tryon"],
         "source_url": "https://www.underarmour.com/en-us/p/jackets_and_vests/womens_ua_storm_swacket/1375127.html",
         "retrieved_on": "2026-11-29"}
    e.update(kw)
    return e


def test_valid_entry(tiny_dir):
    assert V.validate([entry()], tiny_dir)["errors"] == []


@pytest.mark.parametrize("kw,fragment", [
    ({"sku_id": "UA-0000000"}, "not in the PIM"),
    ({"sku_id": "UA-1326413", "color_code": "999", "file": "UA-1326413_001.jpg",
      "source_url": "https://www.underarmour.com/en-us/p/x/1326413.html"}, "not in UA-1326413 variants.colors"),
    ({"file": "nope.png"}, "does not exist"),
    ({"source_url": "https://example.com/1375127"}, "not an underarmour.com page"),
    ({"source_url": "https://www.underarmour.com/en-us/p/x/9999999.html"}, "does not contain style"),
    ({"sku_id": "UA-1386424", "color_code": "008", "source_url": "https://www.underarmour.com/p/1386424.html"}, "excluded"),
])
def test_rule_violations(tiny_dir, kw, fragment):
    errs = V.validate([entry(**kw)], tiny_dir)["errors"]
    assert any(fragment in e for e in errs), errs


def test_extension_must_match_format(tiny_dir):
    e = entry(sku_id="UA-1326413", color_code="001", file="UA-1326413_001.jpg",
              source_url="https://www.underarmour.com/en-us/p/x/1326413.html")
    assert any("is PNG but its extension says JPEG" in x for x in V.validate([e], tiny_dir)["errors"])


def test_missing_retrieved_on_is_a_warning_never_filled_in(tiny_dir):
    r = V.validate([entry(retrieved_on="")], tiny_dir)
    assert r["errors"] == [] and any("retrieved_on" in w for w in r["warnings"])


# --- colour rule (2026-12-02): catalog-only main images may have color_code null for any product -------------
TECH_URL = "https://www.underarmour.com/en-us/p/x/1326413.html"


def test_catalog_only_main_image_without_colour_is_valid_for_a_product_with_colours(tiny_dir):
    e = entry(sku_id="UA-1326413", color_code=None, use=["catalog"], source_url=TECH_URL)
    r = V.validate([e], tiny_dir)
    assert r["errors"] == [] and not any("color_code" in w for w in r["warnings"])
    usable, skipped = V.usable_entries([e], tiny_dir)
    assert usable == [e] and skipped == []


def test_null_colour_marked_for_tryon_is_an_error_when_the_pim_lists_colours(tiny_dir):
    e = entry(sku_id="UA-1326413", color_code=None, use=["catalog", "tryon"], source_url=TECH_URL)
    errs = V.validate([e], tiny_dir)["errors"]
    assert any("try-on needs a PIM colour" in x for x in errs), errs
    usable, skipped = V.usable_entries([e], tiny_dir)                 # still served, for the catalog only
    assert usable == [{**e, "use": ["catalog"]}]
    assert [x["why"] for x in skipped] == [V.TRYON_NEEDS_COLOUR]


def test_null_colour_for_tryon_is_fine_when_the_pim_lists_no_colours(tiny_dir):
    usable, skipped = V.usable_entries([entry()], tiny_dir)            # the Swacket: PIM has no colour list
    assert V.validate([entry()], tiny_dir)["errors"] == [] and usable == [entry()] and skipped == []


def test_catalog_only_null_colour_image_is_never_used_for_tryon(tiny_dir, monkeypatch):
    from backend import tryon
    e = entry(sku_id="UA-1326413", color_code=None, use=["catalog", "tryon"], source_url=TECH_URL)
    m = tiny_dir / "manifest.json"
    m.write_text(json.dumps([e]))
    monkeypatch.setattr(V, "IMAGES_DIR", tiny_dir)
    monkeypatch.setattr(V, "MANIFEST_PATH", m)
    assert tryon.available_colours("UA-1326413") == []
    with pytest.raises(tryon.Refusal) as r:
        tryon.product_photo("UA-1326413", None)
    assert r.value.reason == "preview_unavailable_colour"


needs_photos = pytest.mark.skipif(not V.IMAGES_DIR.is_dir() or not any(V.IMAGES_DIR.glob("*.png")),
                                  reason="product photos are kept local (git-ignored)")


def test_usable_entries_skip_invalid_and_duplicates(tiny_dir):
    good = entry()
    bad_colour = entry(sku_id="UA-1379757", color_code="001", file="UA-1375127_main.png",
                       source_url="https://www.underarmour.com/p/1379757.html")
    missing = entry(file="nope.png")
    usable, skipped = V.usable_entries([good, good, bad_colour, missing], tiny_dir)
    assert usable == [good]
    assert sorted(x["why"] for x in skipped) == ["color_code not in the PIM", "duplicate", "file missing"]


@needs_photos
def test_current_manifest_served_entries_are_all_valid():
    """The team's manifest (updated 29 Nov) has entries with colour codes not in the PIM, unsaved files and
    duplicates (reported, never edited by code). The app serves only the valid entries, and those pass every check."""
    usable, skipped = V.usable_entries()
    assert V.validate(usable)["errors"] == []
    served = V.validate(usable)
    assert served["skus_covered"] == 15
    assert served["tryon_ready_skus"] == sorted(__import__("backend.constants", fromlist=["x"]).TRYON_ALLOWED_SKUS)
    assert all(x["why"] in ("color_code not in the PIM", "file missing", "duplicate", V.TRYON_NEEDS_COLOUR)
               for x in skipped)


@needs_photos
def test_manifest_endpoint_serves_only_valid_entries():
    from fastapi.testclient import TestClient
    from backend.app import app
    with TestClient(app) as c:
        r = c.get("/api/images/manifest").json()
    usable, skipped = V.usable_entries()
    assert r["images"] == usable and len(r["skipped"]) == len(skipped)
    assert all((V.IMAGES_DIR / e["file"]).is_file() for e in r["images"])


@needs_photos
def test_product_images_are_served_without_metadata():
    import io
    from fastapi.testclient import TestClient
    from backend.app import app
    usable, _ = V.usable_entries()
    with TestClient(app) as c:
        r = c.get(f"/images/{usable[0]['file']}")
        assert r.status_code == 200 and r.headers["content-type"] == "image/png"
        im = Image.open(io.BytesIO(r.content))
        assert not im.getexif() and not {"exif", "xmp", "XML:com.adobe.xmp", "icc_profile"} & set(im.info)
        assert c.get("/images/not-in-manifest.png").status_code == 404
        assert c.get("/images/..%2Fimages_manifest.json").status_code == 404
