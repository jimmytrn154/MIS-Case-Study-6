"""Region control for the AI styling preview (bug P1, E-30): per-category regions, feathering, compositing, the
preservation guarantee, the alignment and region-changed checks, retry-then-refuse, the mask hint and the pose
detector. Offline: FakeImageClient modes stand in for the image model; every test image is a synthetic mannequin
(backend/synthetic_images.py), never a real person."""
import builtins
from pathlib import Path
import io
import json
import os
import tempfile

import numpy as np
import pytest
from PIL import Image

from backend import audit, config, tryon
from backend import constants as C
from backend import synthetic_images as S
from backend import tryon_regions as R
from backend import validate_images as V
from backend.llm import FakeImageClient

ALL = {k: True for k in C.TRYON_CONSENTS}
SKUS = {"tops": ("UA-1326413", "001"), "footwear": ("UA-3026175", "001"), "bottoms": ("UA-1388823", "001"),
        "bags": ("UA-1384672", "001"), "headwear": ("UA-1376700", "001")}
URL = "https://www.underarmour.com/en-us/p/x/{}.html"


@pytest.fixture
def product_images(tmp_path, monkeypatch):
    d = tmp_path / "images"
    d.mkdir()
    entries = []
    for sku, col in SKUS.values():
        f = f"{sku}_{col}.png"
        Image.new("RGB", (800, 900), (30, 60, 140)).save(d / f, format="PNG")
        entries.append({"sku_id": sku, "color_code": col, "file": f, "source_url": URL.format(sku[3:]),
                        "retrieved_on": "2026-11-29", "use": ["catalog", "tryon"]})
    m = tmp_path / "manifest.json"
    m.write_text(json.dumps({"images": entries}))
    monkeypatch.setattr(V, "IMAGES_DIR", d)
    monkeypatch.setattr(V, "MANIFEST_PATH", m)
    tryon._clean_product_png.cache_clear()
    yield d
    tryon._clean_product_png.cache_clear()


def bp_for(variant=0, size=(1024, 1536)):
    return R.BodyPoints(size, S.body_points(variant, size), 1, "test")


def mask_arr(category, variant=0):
    return np.asarray(R.region_for(category, bp_for(variant))) > 0


def go(kind="tops", client=None, variant=0, photo=None, session="sess-region", locator=None, debug=None, **kw):
    sku, col = SKUS[kind]
    client = client or FakeImageClient()
    out = tryon.run(client, photo=photo if photo is not None else S.silhouette(variant), sku_id=sku, color_code=col,
                    consents=ALL, session_id=session, quality="low", locator=locator or R.SyntheticLocator(variant),
                    debug=debug, **kw)
    return client, out


# --- regions per category (synthetic mannequins, exact points) ---------------------------------------------------
@pytest.mark.parametrize("variant", range(len(S.VARIANTS)))
def test_footwear_region_is_feet_and_ankles_only(variant):
    m, p = mask_arr("footwear", variant), S.body_points(variant)
    ys = np.nonzero(m)[0]
    knee_y = p["left_knee"][1]
    assert ys.min() > knee_y, "footwear region must stay below the knees"
    for side in ("left", "right"):
        x, y, _ = p[f"{side}_foot"]
        assert m[int(y), int(x)]
    assert not m[: int(p["left_hip"][1])].any()


@pytest.mark.parametrize("variant", range(len(S.VARIANTS)))
def test_bottoms_region_is_waist_to_ankles_not_feet(variant):
    m, p = mask_arr("bottoms", variant), S.body_points(variant)
    ankle_y = max(p["left_ankle"][1], p["right_ankle"][1])
    T = abs(((p["left_shoulder"][1] + p["right_shoulder"][1]) / 2) - ((p["left_hip"][1] + p["right_hip"][1]) / 2))
    assert not m[int(ankle_y + 0.03 * T) + 2:].any(), "the feet are never in the bottoms region"
    for side in ("left", "right"):
        x, y, _ = p[f"{side}_knee"]
        assert m[int(y), int(x)]
    assert not m[: int(p["left_shoulder"][1])].any(), "nothing above the waist line"


@pytest.mark.parametrize("variant", range(len(S.VARIANTS)))
def test_tops_region_is_torso_and_arms_never_the_face(variant):
    m, p = mask_arr("tops", variant), S.body_points(variant)
    nx, ny, _ = p["nose"]
    assert not m[int(ny), int(nx)] and not m[int(p["left_eye"][1]), int(p["left_eye"][0])]
    for n in ("left_shoulder", "right_shoulder", "left_elbow", "right_elbow"):
        assert m[int(p[n][1]), int(p[n][0])], n
    assert not m[int(p["left_knee"][1]):].any(), "nothing at or below the knees"


@pytest.mark.parametrize("variant", range(len(S.VARIANTS)))
def test_headwear_region_is_head_top_above_the_eyebrows(variant):
    m, p = mask_arr("headwear", variant), S.body_points(variant)
    eye_y = p["left_eye"][1]
    for n in ("left_eye", "right_eye", "nose"):
        assert not m[int(p[n][1]), int(p[n][0])], n
    assert not m[int(eye_y):].any(), "nothing at or below the eyes"
    assert m[:int(eye_y)].any()


@pytest.mark.parametrize("variant", range(len(S.VARIANTS)))
def test_bags_region_is_straps_plus_side_zone_never_arms(variant):
    m, p = mask_arr("bags", variant), S.body_points(variant)
    bpv = bp_for(variant)
    T = R._torso_unit(bpv)
    arms = np.asarray(R._arm_mask(bpv, bpv.size, T)) > 0
    straps_only = m & arms
    # inside the arms, only strap pixels may be in the region (the straps start inside the shoulders)
    xs = sorted([p["left_shoulder"][0], p["right_shoulder"][0]])
    if straps_only.any():
        assert np.nonzero(straps_only)[1].min() >= xs[0] - 0.1 * T and np.nonzero(straps_only)[1].max() <= xs[1] + 0.1 * T
    assert not m[int(p["nose"][1])].any() and not m[int(p["left_knee"][1]):].any()
    sx = int((p["left_shoulder"][0] + p["right_shoulder"][0]) / 2)
    assert not m[int(p["left_shoulder"][1] + 0.4 * T), sx], "the middle of the chest (between the straps) is kept"


def test_region_descriptions_cover_every_category_and_bags_is_the_only_clothing_exception():
    assert set(C.TRYON_REGION_BY_CATEGORY.values()) == set(C.TRYON_REGION_DESCRIPTION) == set(C.TRYON_CATEGORY_PROMPTS)
    assert "only category in which clothing can change" in C.TRYON_REGION_DESCRIPTION["bags"]
    assert sum("clothing can change" in v for v in C.TRYON_REGION_DESCRIPTION.values()) == 1


@pytest.mark.parametrize("category,drop,reason", [
    ("footwear", ["left_foot"], "region_feet"), ("bottoms", ["right_knee"], "region_legs"),
    ("tops", ["left_hip"], "region_torso"), ("headwear", ["nose"], "region_head"), ("bags", ["right_shoulder"], "region_torso")])
def test_region_needs_its_body_points(category, drop, reason):
    bp = bp_for()
    for n in drop:
        x, y, _ = bp.pts[n]
        bp.pts[n] = (x, y, 0.1)
    with pytest.raises(R.RegionError) as e:
        R.region_for(category, bp)
    assert e.value.reason == reason


def test_point_outside_the_photo_counts_as_not_visible():
    bp = bp_for()
    x, _, v = bp.pts["left_foot"]
    bp.pts["left_foot"] = (x, 1600.0, v)             # below the bottom edge (cropped photo)
    with pytest.raises(R.RegionError):
        R.region_for("footwear", bp)


def test_no_person_and_several_people():
    with pytest.raises(R.RegionError) as e:
        R.region_for("tops", R.BodyPoints((1024, 1536), {}, 0))
    assert e.value.reason == "no_person"
    with pytest.raises(R.RegionError) as e:
        R.region_for("tops", R.BodyPoints((1024, 1536), S.body_points(0), 2))
    assert e.value.reason == "several_people"


# --- canvas, feather, composite --------------------------------------------------------------------------------
@pytest.mark.parametrize("size,out", [((1024, 1536), (1024, 1536)), ((1600, 1000), (1536, 1024)),
                                      ((900, 900), (1024, 1024)), ((600, 1300), (1024, 1536))])
def test_canvas_pads_never_crops(size, out):
    cv = R.to_canvas(Image.new("RGB", size, (10, 20, 30)))
    assert cv.image.size == out
    x0, y0, x1, y1 = cv.box
    assert abs((x1 - x0) / (y1 - y0) - size[0] / size[1]) < 0.01
    assert cv.image.getpixel((x0 + 2, y0 + 2)) == (10, 20, 30)


def test_feather_is_full_inside_zero_outside_and_in_padding():
    region = R.region_for("footwear", bp_for())
    box = (0, 0, 1024, 1536)
    alpha, edit = R.feather(region, box)
    r = np.asarray(region) > 0
    assert (alpha[r] == 255).all()
    assert (alpha[~edit] == 0).all() and edit.mean() < 0.2
    soft = (alpha > 0) & (alpha < 255)
    assert soft.any(), "the edge is soft"
    alpha2, _ = R.feather(region, (0, 0, 1024, 1300))
    assert (alpha2[1300:] == 0).all(), "padding outside the photo box is never edited"


def test_composite_restores_every_pixel_outside_the_region_byte_for_byte():
    orig = Image.open(io.BytesIO(S.silhouette(1))).convert("RGB")
    rng = np.random.default_rng(0)
    gen = Image.fromarray(rng.integers(0, 255, (1536, 1024, 3), dtype=np.uint8), "RGB")   # changes everything
    region = R.region_for("tops", bp_for(1))
    alpha, _ = R.feather(region, (0, 0, 1024, 1536))
    out = R.composite(orig, gen, alpha)
    assert R.outside_identical(orig, out, alpha)
    inside = np.asarray(region) > 0
    assert np.array_equal(np.asarray(out)[inside], np.asarray(gen)[inside])


def test_mask_hint_png_is_transparent_where_edited():
    region = R.region_for("bottoms", bp_for())
    _, edit = R.feather(region, (0, 0, 1024, 1536))
    png = R.mask_hint_png(edit)
    im = Image.open(io.BytesIO(png))
    a = np.asarray(im.convert("RGBA"))[..., 3]
    assert im.size == (1024, 1536) and im.mode == "RGBA"
    assert ((a == 0) == edit).all() and len(png) < 4 * 1024 * 1024          # SDK: < 4 MB, same size as image 1


# --- checks ---------------------------------------------------------------------------------------------------
def _fake_generated(mode, variant=0, kind="tops"):
    orig = Image.open(io.BytesIO(S.silhouette(variant))).convert("RGB")
    region = R.region_for(kind, bp_for(variant))
    alpha, edit = R.feather(region, (0, 0, 1024, 1536))
    res = FakeImageClient(mode=mode).edit(images=[("p.png", S.silhouette(variant)), ("q.png", S.silhouette(0))],
                                         prompt="x", quality="low", size="1024x1536", safety_identifier="t",
                                         mask=R.mask_hint_png(edit))
    gen = Image.open(io.BytesIO(res.png)).convert("RGB")
    return R.measure(orig, gen, alpha, region, (0, 0, 1024, 1536))


@pytest.mark.parametrize("kind", list(SKUS))
def test_faithful_edit_passes_both_checks(kind):
    m = _fake_generated("faithful", kind=kind)
    assert R.verdicts(m) == {"alignment": True, "region_changed": True}, m
    assert m["drift"] < 0.05


def test_outfit_substitution_shows_as_drift_but_alignment_still_passes():
    m = _fake_generated("outfit")
    assert m["drift"] > 0.1, m                                   # the model changed clothes outside the region
    assert R.verdicts(m)["alignment"], m                         # structure unchanged: compositing fixes it


@pytest.mark.parametrize("kind", ["tops", "bottoms", "footwear"])
def test_shifted_output_fails_alignment(kind):
    m = _fake_generated("shift", kind=kind)
    assert not R.verdicts(m)["alignment"], m


def test_unchanged_output_fails_region_changed():
    m = _fake_generated("noop")
    assert not R.verdicts(m)["region_changed"] and m["region_changed"] == 0.0


# --- pipeline -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("kind", list(SKUS))
def test_pipeline_per_category_ok_with_region_and_checks(product_images, kind):
    seen = []
    fake, out = go(kind, debug=seen.append)
    assert out["ok"], out["refused"]
    assert out["region"]["kind"] == kind and out["checks"]["attempts"] == 1
    a = out["checks"]["per_attempt"][0]
    assert a["alignment_ok"] and a["region_changed_ok"] and a["outside_identical"]
    assert fake.edit_calls[0]["mask"] is True and fake.edit_calls[0]["prompt"] == tryon.prompt_for(kind)
    assert {g["check"] for g in out["guards"]} >= {"tryon:region", "tryon:preserve", "tryon:alignment",
                                                   "tryon:region_changed"}
    d = seen[0]
    assert R.outside_identical(d["canvas"], d["composite"], d["alpha"])


def test_outfit_substitution_is_undone_by_the_composite(product_images):
    seen = []
    fake, out = go("footwear", client=FakeImageClient(mode="outfit"), debug=seen.append)
    assert out["ok"]
    d = seen[0]
    assert d["metrics"]["drift"] > 0.1                                       # the model did change the outfit
    orig, comp, alpha = np.asarray(d["canvas"]), np.asarray(d["composite"]), d["alpha"]
    assert np.array_equal(orig[alpha == 0], comp[alpha == 0])                # but the preview doesn't show it
    assert (alpha > 0).mean() < 0.2                                          # only the feet were editable


def test_misaligned_first_try_is_retried_once_and_counts_as_one_preview(product_images):
    fake, out = go("tops", client=FakeImageClient(modes=["shift", "faithful"]), session="sess-retry")
    assert out["ok"] and out["checks"]["attempts"] == 2 and len(fake.edit_calls) == 2
    assert out["checks"]["per_attempt"][0]["alignment_ok"] is False
    assert audit.session_tryon_count("sess-retry") == 1                      # one preview for the cap
    per_call = out["checks"]["per_attempt"][0]["cost_usd"]
    assert out["cost_usd"] == pytest.approx(2 * per_call, abs=1e-6)          # both calls are paid and logged
    assert audit.daily_tryon()["spend_usd"] == pytest.approx(out["cost_usd"], abs=1e-6)


@pytest.mark.parametrize("mode,failed", [("shift", "alignment_ok"), ("noop", "region_changed_ok")])
def test_two_failures_refuse_with_preview_unavailable(product_images, mode, failed):
    fake, out = go("tops", client=FakeImageClient(mode=mode))
    assert not out["ok"] and out["image"] is None and len(fake.edit_calls) == C.TRYON_MAX_ATTEMPTS
    assert out["refused"]["reason"] == "check_failed" and out["refused"]["message"].startswith("Preview unavailable")
    assert all(a[failed] is False for a in out["checks"]["per_attempt"])
    assert out["fit_advice"] is not None and out["cost_usd"] > 0


def test_missing_body_region_refuses_before_any_paid_call(product_images):
    class NoFeet(R.SyntheticLocator):
        def locate(self, im):
            bp = super().locate(im)
            for n in ("left_foot", "right_foot", "left_heel", "right_heel"):
                x, y, _ = bp.pts[n]
                bp.pts[n] = (x, y, 0.0)
            return bp
    fake, out = go("footwear", locator=NoFeet(0))
    assert out["refused"]["reason"] == "region_feet" and "feet" in out["refused"]["message"]
    assert not fake.edit_calls and out["cost_usd"] == 0


def test_no_person_found_refuses(product_images):
    class Nobody:
        name = "nobody"

        def locate(self, im):
            return R.BodyPoints(im.size, {}, 0, "nobody")
    fake, out = go("tops", locator=Nobody())
    assert out["refused"]["reason"] == "no_person" and not fake.edit_calls


def test_resized_model_output_is_brought_back_to_the_canvas(product_images):
    fake, out = go("tops", client=FakeImageClient(mode="resize"))
    assert out["ok"] and out["checks"]["per_attempt"][0]["output_px"] == [512, 768]


def test_landscape_photo_uses_landscape_canvas_and_preview_keeps_the_photo_framing(product_images):
    photo = S.silhouette(0, size=(1500, 1000))
    fake, out = go("headwear", photo=photo)
    assert fake.edit_calls[0]["size"] == "1536x1024"
    im = Image.open(io.BytesIO(__import__("base64").b64decode(out["image"].split(",", 1)[1])))
    assert abs(im.width / im.height - 1.5) < 0.01                            # same framing as the upload


def test_mask_hint_can_be_turned_off(product_images):
    fake, out = go("tops", client=FakeImageClient(mode="outfit"), send_mask=False)
    assert fake.edit_calls[0]["mask"] is False and out["checks"]["mask_hint"] is False


def test_bag_caption_says_clothing_under_straps_is_ai_drawn(product_images):
    _, out = go("bags")
    assert out["caption"] == f"{C.TRYON_CAPTION}. {C.TRYON_CAPTION_BAG_NOTE}"
    png = __import__("base64").b64decode(out["image"].split(",", 1)[1])
    assert tryon.has_watermark(png) and Image.open(io.BytesIO(png)).info["Description"] == out["caption"]
    _, tops = go("tops")
    assert tops["caption"] == C.TRYON_CAPTION
    e = tryon.eligibility(SKUS["bags"][0], "001", "sess-cap")
    assert e["caption"] == out["caption"] and "under the straps" in e["region"]["description"]


def test_prompt_is_base_plus_category_and_version_covers_all():
    for kind in C.TRYON_CATEGORY_PROMPTS:
        p = tryon.prompt_for(kind)
        assert p.startswith(C.TRYON_PROMPT) and p.endswith(C.TRYON_CATEGORY_PROMPTS[kind])
    assert "Keep the background" in C.TRYON_PROMPT and "light-grey background" not in C.TRYON_PROMPT


def test_detector_unavailable_turns_tryon_off(product_images):
    prev = (tryon._LOCATOR, tryon._LOCATOR_ERROR)
    try:
        tryon._LOCATOR, tryon._LOCATOR_ERROR = None, "FileNotFoundError: model missing"
        e = tryon.eligibility(SKUS["tops"][0], "001", "sess-det")
        assert not e["eligible"] and e["reason"] == "detector_unavailable"
        out = tryon.run(FakeImageClient(), photo=S.silhouette(), sku_id=SKUS["tops"][0], color_code="001",
                        consents=ALL, session_id="sess-det")
        assert out["refused"]["reason"] == "detector_unavailable"
    finally:
        tryon._LOCATOR, tryon._LOCATOR_ERROR = prev


# --- the real detector (MediaPipe), when its model file is installed ------------------------------------------
MODEL = R.MODELS_DIR / C.TRYON_POSE_MODEL["file"]
needs_model = pytest.mark.skipif(not MODEL.exists(), reason="run: python -m backend.fetch_models")


def test_checksum_mismatch_is_refused(tmp_path):
    bad = tmp_path / C.TRYON_POSE_MODEL["file"]
    bad.write_bytes(b"not the model")
    with pytest.raises(ValueError, match="checksum"):
        R.MediaPipeLocator(bad)
    with pytest.raises(FileNotFoundError):
        R.MediaPipeLocator(tmp_path / "missing.task")


@needs_model
def test_mediapipe_runs_in_memory_and_finds_no_person_on_a_mannequin(monkeypatch):
    loc = R.MediaPipeLocator()
    im = Image.open(io.BytesIO(S.silhouette(0))).convert("RGB")
    writes = []
    real_open = builtins.open

    def spy(file, mode="r", *a, **k):
        writes.append((str(file), mode))
        return real_open(file, mode, *a, **k)
    monkeypatch.setattr(builtins, "open", spy)
    monkeypatch.setattr(io, "open", spy)
    for name in ("TemporaryFile", "NamedTemporaryFile", "mkstemp", "mkdtemp"):
        monkeypatch.setattr(tempfile, name, lambda *a, **k: (_ for _ in ()).throw(AssertionError(name)))
    before = set(os.listdir(tempfile.gettempdir()))
    try:
        bp = loc.locate(im)
    finally:
        monkeypatch.undo()
        loc.close()
    assert writes == [] and set(os.listdir(tempfile.gettempdir())) == before   # no file opened at all
    assert bp.n_people == 0       # a grey mannequin is not a person to the detector: why red-team uses exact points


@needs_model
def test_pipeline_with_the_real_detector_opens_no_file(product_images, monkeypatch):
    """The whole request with MediaPipe in the loop (loaded before the request, as at app startup): no file is
    opened for writing and no temp file is made. A mannequin is not a person to the detector, so the request is
    refused before any paid call."""
    loc = R.MediaPipeLocator()
    tryon._clean_product_png(str(product_images / "UA-1326413_001.png"),
                             (product_images / "UA-1326413_001.png").stat().st_mtime_ns)   # warm the product cache
    writes = []
    real_open, real_os_open = builtins.open, os.open

    def spy_open(file, mode="r", *a, **k):
        if any(ch in mode for ch in "wax+"):
            writes.append((str(file), mode))
        return real_open(file, mode, *a, **k)

    def spy_os_open(path, flags, *a, **k):
        if flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT) and not str(path).endswith((".db", ".db-journal", ".db-wal")):
            writes.append(("os.open", str(path)))
        return real_os_open(path, flags, *a, **k)
    monkeypatch.setattr(builtins, "open", spy_open)
    monkeypatch.setattr(io, "open", spy_open)
    monkeypatch.setattr(os, "open", spy_os_open)
    for name in ("SpooledTemporaryFile", "TemporaryFile", "NamedTemporaryFile", "mkstemp", "mkdtemp"):
        monkeypatch.setattr(tempfile, name, lambda *a, **k: (_ for _ in ()).throw(AssertionError("tempfile")))
    try:
        fake, out = go("tops", locator=loc, session="sess-mp")
    finally:
        monkeypatch.undo()
        loc.close()
    assert writes == [], writes
    assert out["refused"]["reason"] == "no_person" and not fake.edit_calls and out["cost_usd"] == 0


# --- live evaluation script, offline (fake model, mannequin points) ---------------------------------------------
def test_eval_script_writes_report_and_sheets_and_respects_the_budget(product_images, tmp_path):
    from backend import eval_tryon as E
    out = tmp_path / "eval"
    out.mkdir()
    rep = E.run_eval(FakeImageClient(), S.silhouette(0), out, budget=5.0, quality="low", variants=[True, False],
                     locator=R.SyntheticLocator(0))
    kinds = {r["category"] for r in rep["results"]}
    assert kinds == {"tops", "footwear", "bottoms", "bags", "headwear"}
    assert (out / "report.json").exists() and (out / "report.md").exists() and (out / "contact_all.png").exists()
    assert all(Path(p).exists() for p in rep["contact_sheets"].values())
    on = [r for r in rep["results"] if r["mask_hint"]]
    assert on and all(r["ok"] for r in on)                       # the faithful fake edits inside the mask
    stopped = E.run_eval(FakeImageClient(), S.silhouette(0), out, budget=0.01, quality="low", variants=[True],
                         locator=R.SyntheticLocator(0))
    assert stopped["results"] == [] and stopped["stopped"].startswith("budget stop")


def test_eval_script_refuses_paths_inside_the_repo():
    from backend import eval_tryon as E
    assert not E._outside_repo(config.REPO_ROOT / "docs" / "me.jpg")
    assert E._outside_repo(config.REPO_ROOT.parent / "elsewhere")
