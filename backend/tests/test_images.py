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


needs_photos = pytest.mark.skipif(not V.IMAGES_DIR.is_dir() or not any(V.IMAGES_DIR.glob("*.png")),
                                  reason="product photos are kept local (git-ignored)")


@needs_photos
def test_current_manifest_known_state():
    """Team manifest as of 29 Nov: every SKU/colour/URL/allow-list check passes; the only errors are the two
    colourway files the team listed but has not saved yet (TODO(images))."""
    r = V.validate()
    assert r["skus_covered"] == 15
    assert all("does not exist" in e for e in r["errors"]), r["errors"]
    assert sorted(e.split("'")[1] for e in r["errors"]) == ["UA-1326413_100.jpg", "UA-1388823_410.jpg"]
    assert r["tryon_ready_skus"] == sorted(__import__("backend.constants", fromlist=["x"]).TRYON_ALLOWED_SKUS)


@needs_photos
def test_manifest_endpoint_serves_only_existing_files():
    from fastapi.testclient import TestClient
    from backend.app import app
    with TestClient(app) as c:
        r = c.get("/api/images/manifest").json()
    assert len(r["images"]) == 15 and r["skipped_missing_files"] == 2
    assert all((V.IMAGES_DIR / e["file"]).is_file() for e in r["images"])
