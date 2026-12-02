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
CATEGORY = {"tops": "tops", "footwear": "footwear", "bottoms": "bottoms", "bags": "bags", "headwear": "headwear"}
BOX = (0, 0, 1024, 1536)


def _fake_generated(mode, variant=0, kind="tops", legacy=False, parts=False, return_all=False):
    orig = Image.open(io.BytesIO(S.silhouette(variant))).convert("RGB")
    bp = bp_for(variant)
    if parts:
        bp.parts = S.body_parts(variant)
    region = R.region_for(CATEGORY[kind], bp)
    protected = R.protected_for(CATEGORY[kind], bp)
    edit = R.edit_limit(region, protected, BOX)
    res = FakeImageClient(mode=mode).edit(images=[("p.png", S.silhouette(variant)), ("q.png", S.silhouette(0))],
                                         prompt="x", quality="low", size="1024x1536", safety_identifier="t",
                                         mask=R.mask_hint_png(edit))
    gen = Image.open(io.BytesIO(res.png)).convert("RGB")
    alpha = R.feather(region, BOX)[0] if legacy else R.content_alpha(region, protected, BOX, orig, gen)
    m = R.measure(orig, gen, alpha, region, BOX)
    if return_all:
        return m, orig, gen, alpha, protected
    return m


@pytest.mark.parametrize("kind", list(SKUS))
def test_faithful_edit_passes_both_checks(kind):
    m = _fake_generated("faithful", kind=kind)
    assert R.verdicts(m) == {"alignment": True, "region_changed": True, "ghosting": True}, m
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
    fake, out = go(kind, debug=seen.append, send_mask=True)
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
    photo_h = im.height - int(im.info["CaptionBandPx"])                      # caption band sits below the photo
    assert abs(im.width / photo_h - 1.5) < 0.01                              # same framing as the upload


def test_caption_band_never_covers_shoes_with_feet_at_the_bottom_edge(product_images):
    """Feet 9 px from the bottom of the photo: the caption band is added as padding below the photo, so every pixel
    of the photo area (shoes included) is the composite's own, apart from the faint diagonal mark."""
    full = Image.open(io.BytesIO(S.silhouette(0)))
    pts = S.body_points(0, full.size)
    cut = int(max(pts["left_foot"][1], pts["right_foot"][1])) + 14          # leg_bottom + 9 px
    buf = io.BytesIO()
    full.crop((0, 0, full.width, cut)).save(buf, format="PNG")

    class FeetAtEdge(R.SyntheticLocator):                                    # same coordinates: the crop is at the bottom
        def locate(self, im):
            return R.BodyPoints(im.size, S.body_points(0, (1024, 1536)), 1, self.name)
    seen = []
    fake, out = go("footwear", photo=buf.getvalue(), locator=FeetAtEdge(0), debug=seen.append)
    assert out["ok"], out["refused"]
    im = Image.open(io.BytesIO(__import__("base64").b64decode(out["image"].split(",", 1)[1]))).convert("RGB")
    band = int(Image.open(io.BytesIO(__import__("base64").b64decode(out["image"].split(",", 1)[1]))).info["CaptionBandPx"])
    assert band == tryon.caption_band_px(cut) and im.size == (1024, cut + band)
    x0, y0, x1, y1 = seen[-1]["box"]
    comp = np.asarray(seen[-1]["composite"].convert("RGB").crop((x0, y0, x1, y1))).astype(int)
    shown = np.asarray(im.crop((0, 0, 1024, cut))).astype(int)
    feet = slice(cut - 40, cut)                                              # the shoes' rows, at the photo's edge
    assert np.abs(shown[feet] - comp[feet]).mean() < 12                      # only the faint diagonal mark
    assert np.abs(shown[feet] - np.array(tryon._BAND)).mean() > 60           # no caption band over the shoes
    assert np.abs(np.asarray(im.crop((0, cut + 4, 20, cut + band - 4))) - np.array(tryon._BAND)).mean() < 12
    assert tryon.has_watermark(base64_png(out))


def base64_png(out) -> bytes:
    return __import__("base64").b64decode(out["image"].split(",", 1)[1])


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



# --- E-33: no double exposure, protected face, real hair outline ----------------------------------------------
@pytest.mark.parametrize("kind", ["headwear", "tops", "footwear", "bottoms", "bags"])
def test_overdrawn_product_ghosts_with_the_old_wide_feather_but_not_with_the_seam(kind):
    """Regression (E-33): the model draws a little past the region (a cap's brim) and re-renders the rest of the
    person differently, as the live model does. The old wide feather showed both images at once."""
    old = _fake_generated("regen", kind=kind, legacy=True)
    new = _fake_generated("regen", kind=kind)
    assert old["ghost_width_px"] > C.TRYON_GHOST_MAX_WIDTH_PX, old
    assert new["ghost_width_px"] <= C.TRYON_GHOST_MAX_WIDTH_PX and R.verdicts(new)["ghosting"], new


@pytest.mark.parametrize("kind", ["headwear", "tops", "footwear", "bottoms", "bags"])
@pytest.mark.parametrize("parts", [False, True])
def test_protected_pixels_are_byte_identical_after_compositing(kind, parts):
    m, orig, gen, alpha, protected = _fake_generated("overdraw", kind=kind, parts=parts, return_all=True)
    out = R.composite(orig, gen, alpha)
    assert (alpha[protected] == 0).all()
    assert R.protected_identical(orig, out, protected) and R.outside_identical(orig, out, alpha)


def test_headwear_never_touches_the_face_below_the_eyebrows():
    for parts in (False, True):
        bp = bp_for(0)
        if parts:
            bp.parts = S.body_parts(0)
        prot = R.protected_for("headwear", bp)
        p = S.body_points(0)
        for n in ("left_eye", "right_eye", "nose"):
            assert prot[int(p[n][1]), int(p[n][0])], (n, parts)
        assert not prot[: int(R._head(bp)[3])].any(), "nothing above the eyebrows is protected"


def test_headwear_region_covers_the_real_hair_with_body_parts():
    bp = bp_for(0)
    plain = np.asarray(R.region_for("headwear", bp)) > 0
    bp.parts = S.body_parts(0)
    with_parts = np.asarray(R.region_for("headwear", bp)) > 0
    hair = bp.part(R.HAIR)
    assert hair.any() and (with_parts[hair]).all() and with_parts.sum() >= plain.sum()


def test_tops_protect_hair_and_face_with_body_parts():
    bp = bp_for(0)
    bp.parts = S.body_parts(0)
    prot = R.protected_for("tops", bp)
    assert prot[bp.part(R.HAIR)].all() and prot[bp.part(R.FACE_SKIN)].all()


def test_seam_keeps_photo_where_the_model_left_pixels_unchanged():
    """In the band around the region, unchanged pixels stay the photo's own (no needless blending)."""
    m, orig, gen, alpha, protected = _fake_generated("faithful", kind="headwear", return_all=True)
    o, g = np.asarray(orig, dtype=np.int16), np.asarray(gen, dtype=np.int16)
    same = np.abs(o - g).max(axis=2) == 0
    band_same = same & (alpha > 0)
    assert band_same.sum() < 0.02 * (alpha > 0).sum()


def test_pipeline_records_ghosting_check(product_images):
    fake, out = go("headwear", client=FakeImageClient(mode="overdraw"), send_mask=True)
    assert out["ok"], out["refused"]
    a = out["checks"]["per_attempt"][0]
    assert a["ghosting_ok"] and a["ghost_width_px"] <= C.TRYON_GHOST_MAX_WIDTH_PX
    assert any(g["check"] == "tryon:ghosting" for g in out["guards"])


@needs_model
def test_segmenter_runs_in_memory_and_reports_parts(monkeypatch):
    seg_file = R.MODELS_DIR / C.TRYON_SEGMENT_MODEL["file"]
    if not seg_file.exists():
        pytest.skip("segmenter model not installed")
    loc = R.MediaPipeLocator()
    assert loc.has_segmenter and "segmenter" in loc.name
    im = Image.open(io.BytesIO(S.silhouette(0))).convert("RGB")
    writes = []
    real_open = builtins.open
    monkeypatch.setattr(builtins, "open", lambda f, mode="r", *a, **k: (writes.append(str(f)), real_open(f, mode, *a, **k))[1])
    try:
        bp = loc.locate(im)
    finally:
        monkeypatch.undo()
        loc.close()
    assert writes == [] and bp.parts is not None and bp.parts.shape == (1536, 1024)


def test_segmenter_missing_falls_back_to_geometry(tmp_path):
    if not MODEL.exists():
        pytest.skip("pose model not installed")
    loc = R.MediaPipeLocator(segment_path=tmp_path / "missing.tflite")
    try:
        assert not loc.has_segmenter and "FileNotFoundError" in loc.segmenter_error
        assert loc.locate(Image.open(io.BytesIO(S.silhouette(0))).convert("RGB")).parts is None
    finally:
        loc.close()


# --- E-34: the old item is covered, and the model may not move the body ----------------------------------------
def _hooded_bp(variant=0):
    return R.BodyPoints((1024, 1536), S.body_points(variant), 1, "t", S.body_parts(variant, hood=True))


@pytest.mark.parametrize("variant", range(len(S.VARIANTS)))
def test_old_hood_is_in_the_tops_edit_area(variant):
    bp = _hooded_bp(variant)
    region = R.region_for("tops", bp)
    prot = R.protected_for("tops", bp)
    old = R.old_item_mask("tops", bp, region) & ~prot
    hood = (S.body_parts(variant, hood=True) == R.CLOTHES) & (S.body_parts(variant) != R.CLOTHES) & ~prot
    geometric = np.asarray(region) > 0
    assert (hood & ~geometric).any(), "the hood sticks out of the geometric region (the E-34 case)"
    assert (hood & ~geometric & ~old).sum() == 0, "every hood pixel outside the geometry is covered as old item"


def test_old_item_never_reaches_the_trousers():
    bp = _hooded_bp(0)
    old = R.old_item_mask("tops", bp, R.region_for("tops", bp))
    T = R._torso_unit(bp)
    hip_y = (bp.xy("left_hip")[1] + bp.xy("right_hip")[1]) / 2
    assert not old[int(hip_y + 0.45 * T) + 1:].any()


def test_existing_hat_is_old_item_for_headwear():
    bp = bp_for(0)
    parts = S.body_parts(0)
    cx, eye_y, hw, brow_y = R._head(bp)
    parts[max(0, int(eye_y - 1.25 * hw)):int(brow_y) - 4, int(cx - 0.9 * hw):int(cx + 0.9 * hw)] = R.OTHERS   # wide hat
    bp.parts = parts
    region = R.region_for("headwear", bp)
    old = R.old_item_mask("headwear", bp, region)
    hat = parts == R.OTHERS
    assert (hat & ~(np.asarray(region) > 0)).any() and old[hat].mean() > 0.95


def test_bags_replace_nothing_and_no_parts_means_no_old_item():
    bp = _hooded_bp(0)
    assert not R.old_item_mask("bags", bp, R.region_for("bags", bp)).any()
    plain = bp_for(0)
    assert not R.old_item_mask("tops", plain, R.region_for("tops", plain)).any()


def test_leftover_share():
    old = np.zeros((10, 10), dtype=bool)
    old[2:6, 2:6] = True
    alpha = np.zeros((10, 10), dtype=np.uint8)
    assert R.leftover_share(np.zeros_like(old), alpha) is None
    assert R.leftover_share(old, alpha) == 1.0
    alpha[2:6, 2:6] = 255
    assert R.leftover_share(old, alpha) == 0.0
    alpha[2:4, 2:6] = 0
    assert R.leftover_share(old, alpha) == 0.5


def test_pose_shift_flags_a_moved_wrist_and_a_missing_body():
    before = bp_for(0)
    same = R.pose_shift(before, bp_for(0))
    assert same["ok"] and same["max_shift"] == 0.0
    moved = bp_for(0)
    x, y, v = moved.pts["right_wrist"]
    T = R._torso_unit(before)
    moved.pts["right_wrist"] = (x, y + 0.3 * T, v)                   # arm dropped (the E-34 case)
    r = R.pose_shift(before, moved)
    assert not r["ok"] and r["point"] == "right_wrist" and r["max_shift"] == pytest.approx(0.3, abs=0.01)
    small = bp_for(0)
    small.pts["right_wrist"] = (x + 0.03 * T, y, v)
    assert R.pose_shift(before, small)["ok"]
    gone = R.pose_shift(before, R.BodyPoints(before.size, {}, 0))
    assert not gone["ok"] and gone["missing"]


class _MovesArm(R.SyntheticLocator):
    """Stub detector: on the model's output, the right wrist has dropped (the model changed the pose)."""

    def locate_output(self, im, reference):
        out = R.BodyPoints(reference.size, dict(reference.pts), 1, "stub")
        x, y, v = out.pts["right_wrist"]
        out.pts["right_wrist"] = (x, y + 0.3 * R._torso_unit(reference), v)
        return out


def test_pipeline_refuses_a_preview_that_moves_the_body(product_images):
    fake, out = go("tops", locator=_MovesArm(0))
    assert not out["ok"] and len(fake.edit_calls) == C.TRYON_MAX_ATTEMPTS
    assert out["refused"]["reason"] == "pose_changed" and "arms or legs" in out["refused"]["message"]
    a = out["checks"]["per_attempt"][0]
    assert a["pose_ok"] is False and a["pose_point"] == "right_wrist"


def test_pipeline_covers_the_hood_on_a_hooded_mannequin(product_images):
    seen = []
    loc = R.SyntheticLocator(0, with_parts=True)
    loc.locate = lambda im, _l=loc: R.BodyPoints(im.size, S.body_points(0, im.size), 1, "t",
                                                 S.body_parts(0, im.size, hood=True))
    fake, out = go("tops", photo=S.silhouette(0, hood=True), locator=loc, debug=seen.append, send_mask=True)
    assert out["ok"], out["refused"]
    a = out["checks"]["per_attempt"][-1]
    assert a["leftover"] == 0.0 and a["leftover_ok"] and a["pose_ok"]
    d = seen[-1]
    hood = (S.body_parts(0, hood=True) == R.CLOTHES) & (S.body_parts(0) != R.CLOTHES) & ~d["protected"]
    assert (d["alpha"][hood] > 0).all(), "no hood pixel is restored from the photo"


def test_pose_moves_judged_by_where_the_limb_is():
    before = bp_for(0)
    T = R._torso_unit(before)
    x, y, v = before.pts["right_wrist"]
    after = bp_for(0)
    after.pts["right_wrist"] = (x, y - 0.3 * T, v)
    h, w = 1536, 1024
    everywhere = np.ones((h, w), dtype=bool)
    r = R.pose_shift(before, after, everywhere)
    assert r["ok"] and r["fine"] == ["right_wrist"]                    # inside both times: the model draws it all
    nowhere = np.zeros((h, w), dtype=bool)
    r = R.pose_shift(before, after, nowhere)
    assert r["ok"] and r["fine"] == ["right_wrist"]                    # outside both times: the photo shows it all
    crossing = np.zeros((h, w), dtype=bool)
    crossing[:, : int(x)] = True                                        # the edit edge runs through the hand
    r = R.pose_shift(before, after, crossing)
    assert not r["ok"] and r["bad"] == ["right_wrist"]                 # floating fingers
    moved_out = np.zeros((h, w), dtype=bool)
    moved_out[int(y - 0.1 * T):, :] = True                              # old place inside, new place outside
    r = R.pose_shift(before, after, moved_out)
    assert not r["ok"] and r["bad"] == ["right_wrist"]
    assert not R.pose_shift(before, after, None)["ok"]                 # without an edit area, any big move fails



def test_mask_hint_is_off_by_default_and_the_pipeline_still_passes(product_images):
    """Live eval 2026-11-30: the mask hint made the model re-pose arms and hands, so it is off by default. Without
    it, the (fake) model re-renders the whole person; the composite keeps only the region."""
    assert C.TRYON_SEND_MASK_HINT is False
    for kind in SKUS:
        fake, out = go(kind, session=f"sess-nomask-{kind}")          # one session each: the cap is per session
        assert out["ok"], (kind, out["refused"])
        assert fake.edit_calls[0]["mask"] is False and out["checks"]["mask_hint"] is False
