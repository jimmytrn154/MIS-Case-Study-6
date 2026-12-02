"""M7 replay support (CLAUDE.md §13): private asset bundle, recorded fixtures, disposable-DB cap seeding."""
import json
import re
import subprocess

import pytest
from PIL import Image

from backend import audit, config
from backend import constants as C
from backend import export_replay_assets as X
from backend import record_tryon as R
from backend import synthetic_images as S
from backend import tryon
from backend.llm import FakeImageClient
from backend.tests.test_tryon import product_images  # noqa: F401 - shared fixture (temp manifest + photos)

FIXTURES_API = config.REPO_ROOT / "frontend" / "replay" / "fixtures" / "api.json"
REVIEWED = {"confirmed": list(R.REVIEW_CHECKS)}


def committed_cap() -> int:
    """MAX_TRYON_PER_SESSION as committed (the owner's working copy may differ)."""
    src = subprocess.run(["git", "show", "HEAD:backend/constants.py"], cwd=config.REPO_ROOT, capture_output=True,
                         text=True, check=True).stdout
    return int(re.search(r"^MAX_TRYON_PER_SESSION\s*=\s*(\d+)", src, re.M).group(1))


def test_export_bundles_only_reviewed_watermarked_previews(product_images, tmp_path, monkeypatch):
    priv = tmp_path / "private"
    monkeypatch.setattr(R, "FIXTURES", priv / "tryon")
    R.record(FakeImageClient(), S.silhouette(1), "CONSENT-X", ["UA-1326413"], "medium", reviewer="Repo owner",
             review=lambda *a: REVIEWED)
    # an unreviewed fixture placed by hand is skipped
    (priv / "tryon" / "UA-9999999_001.json").write_text(json.dumps({"sku_id": "UA-9999999", "color_code": "001"}))
    r = X.export(priv)
    assert r["tryon_previews"] == 1 and any("not confirmed" in s for s in r["skipped"])
    data = json.loads((priv / "replay_assets.json").read_text())
    t = data["tryon"][0]
    assert t["sku_id"] == "UA-1326413" and t["image"].startswith("data:image/jpeg;base64,")
    assert t["source_photo"].startswith("data:image/jpeg;base64,") and t["human_review"]["reviewer"] == "Repo owner"
    assert t["result"]["fit_advice"] and t["result"]["caption"] == C.TRYON_CAPTION and "caps" not in t["result"]
    assert set(data["images"]) == {e["file"] for e in tryon.usable_manifest()[0]}


def test_export_refuses_a_folder_inside_the_repo():
    with pytest.raises(SystemExit, match="outside the repo"):
        X.export(config.REPO_ROOT / "frontend" / "replay" / "private")


def test_export_photos_are_downscaled_without_metadata(product_images, tmp_path):
    import base64
    import io
    imgs = X.product_images()
    assert imgs
    for url in imgs.values():
        im = Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1])))
        assert max(im.size) <= X.IMAGE_MAX_EDGE and not im.getexif() and "icc_profile" not in im.info


def test_seed_cap_refuses_the_app_audit_db(monkeypatch):
    from backend import replay_support as RS
    monkeypatch.delenv("AUDIT_DB_PATH", raising=False)
    with pytest.raises(SystemExit, match="disposable"):
        RS.seed_cap("x")
    monkeypatch.setenv("AUDIT_DB_PATH", str(config.BACKEND_DIR / "audit.db"))
    with pytest.raises(SystemExit, match="disposable"):
        RS.seed_cap("x")


def test_seed_cap_marks_the_session_without_spend(tmp_path, monkeypatch):
    from backend import replay_support as RS
    db = tmp_path / "rec.db"
    monkeypatch.setenv("AUDIT_DB_PATH", str(db))
    RS.seed_cap("replay-cap-demo")
    assert audit.session_tryon_count("replay-cap-demo") == config.MAX_TRYON_PER_SESSION
    assert audit.daily_tryon()["count"] == 0 and audit.daily_tryon()["spend_usd"] == 0
    assert tryon.caps_status("replay-cap-demo")["session_hit"] is True


@pytest.mark.skipif(not FIXTURES_API.exists(), reason="replay fixtures not recorded yet (npm run record)")
def test_recorded_fixtures_use_the_committed_cap_and_hold_no_secrets_or_images():
    raw = FIXTURES_API.read_text(encoding="utf-8")
    fx = json.loads(raw)
    assert fx["backend"]["tryon_session_max"] == fx["backend"]["committed_session_max"] == committed_cap()
    for key, ex in fx["exchanges"].items():
        caps = json.dumps(ex["body"])
        for m in re.finditer(r'"session_max": (\d+)', caps):
            assert int(m.group(1)) == committed_cap(), key
    assert not re.search(r"sk-[A-Za-z0-9_-]{16,}", raw)                    # no API key
    assert "data:image" not in raw                                        # no images in the committed fixtures
    assert not any("session_id" in k for k in fx["exchanges"])           # tab session ids are dropped from keys
