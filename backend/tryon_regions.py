"""Deterministic region control for the AI styling preview (bug P1, 2026-11-29; error log E-30).

The image model regenerates the whole picture, so a prompt alone cannot keep the rest of the outfit (or the face)
unchanged. This module makes preservation a property of code:

  1. body points   -> located on the shopper's photo (MediaPipe pose, run locally; or exact points for synthetic
                      mannequins in tests and red-team fixtures)
  2. edit region   -> one geometric region per product category (footwear, bottoms, tops, headwear, bags)
  3. composite     -> generated pixels are kept only inside the region (soft, feathered edge); every pixel outside
                      the feathered edge is copied back from the original, byte for byte
  4. checks        -> drift (what the model changed outside the region, diagnostic), boundary alignment (did the
                      model move the person, which would show as a doubled edge; blocking) and region changed
                      (was the product actually applied; blocking)

Everything here is pure image arithmetic on in-memory arrays: no files, no network, no logging of pixels.
Region geometry factors are approximations of body proportions, not product data; check thresholds live in
constants.py.
"""
from __future__ import annotations

import hashlib
import io
import math
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from backend import constants as C

POINT_NAMES = ("nose", "left_eye", "right_eye", "left_ear", "right_ear", "left_shoulder", "right_shoulder",
               "left_elbow", "right_elbow", "left_wrist", "right_wrist", "left_hip", "right_hip", "left_knee",
               "right_knee", "left_ankle", "right_ankle", "left_heel", "right_heel", "left_foot", "right_foot")

# MediaPipe Pose Landmarker indices (33 landmarks) for the points we use
_MP_INDEX = {"nose": 0, "left_eye": 2, "right_eye": 5, "left_ear": 7, "right_ear": 8, "left_shoulder": 11,
             "right_shoulder": 12, "left_elbow": 13, "right_elbow": 14, "left_wrist": 15, "right_wrist": 16,
             "left_hip": 23, "right_hip": 24, "left_knee": 25, "right_knee": 26, "left_ankle": 27,
             "right_ankle": 28, "left_heel": 29, "right_heel": 30, "left_foot": 31, "right_foot": 32}

VIS_MIN = 0.5            # a point counts as visible at MediaPipe visibility >= 0.5


class RegionError(Exception):
    """The photo doesn't show what the region needs (reason is a tryon MESSAGES key)."""

    def __init__(self, reason: str, detail: str = ""):
        super().__init__(reason)
        self.reason, self.detail = reason, detail


@dataclass
class BodyPoints:
    size: tuple[int, int]                                   # (w, h) of the image the points refer to
    pts: dict[str, tuple[float, float, float]] = field(default_factory=dict)   # name -> (x px, y px, visibility)
    n_people: int = 1
    source: str = "mediapipe"

    def ok(self, name: str) -> bool:
        p = self.pts.get(name)
        if not p or p[2] < VIS_MIN:
            return False
        w, h = self.size
        return 0 <= p[0] < w and 0 <= p[1] < h

    def xy(self, name: str) -> tuple[float, float]:
        p = self.pts[name]
        return p[0], p[1]

    def transformed(self, scale: float, dx: float, dy: float, size: tuple[int, int]) -> "BodyPoints":
        return BodyPoints(size, {k: (x * scale + dx, y * scale + dy, v) for k, (x, y, v) in self.pts.items()},
                          self.n_people, self.source)


# =============================================================================
# Locators
# =============================================================================
MODELS_DIR = Path(__file__).resolve().parent / "models"


class MediaPipeLocator:
    """Pose landmarks from MediaPipe's Pose Landmarker (Apache-2.0), run locally on the in-memory image.
    The model file is read once at construction (startup), checked against its pinned SHA-256, and kept as bytes,
    so a try-on request never opens a file."""

    name = "mediapipe-pose-landmarker"

    def __init__(self, model_path: Optional[Path] = None):
        spec = C.TRYON_POSE_MODEL
        path = model_path or (MODELS_DIR / spec["file"])
        if not path.exists():
            raise FileNotFoundError(f"{path.name} missing; run: python -m backend.fetch_models")
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if digest != spec["sha256"]:
            raise ValueError(f"{path.name} checksum {digest[:12]}… does not match the pinned {spec['sha256'][:12]}…")
        import mediapipe as mp                                    # imported once here, never inside a request
        from mediapipe.tasks.python import BaseOptions, vision
        self._mp = mp
        opts = vision.PoseLandmarkerOptions(
            base_options=BaseOptions(model_asset_buffer=data), running_mode=vision.RunningMode.IMAGE,
            num_poses=2, min_pose_detection_confidence=0.5, min_pose_presence_confidence=0.5)
        self._lm = vision.PoseLandmarker.create_from_options(opts)
        self._lock = threading.Lock()

    def close(self) -> None:
        """Release the native landmarker (call before interpreter shutdown: MediaPipe's own __del__ fails once
        Python's thread pools have stopped)."""
        lm, self._lm = getattr(self, "_lm", None), None
        if lm is not None:
            try:
                lm.close()
            except Exception:  # noqa: BLE001
                pass

    def locate(self, im: Image.Image) -> BodyPoints:
        arr = np.ascontiguousarray(np.asarray(im.convert("RGB"), dtype=np.uint8))
        with self._lock:
            res = self._lm.detect(self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=arr))
        w, h = im.size
        poses = res.pose_landmarks or []
        if not poses:
            return BodyPoints((w, h), {}, 0, self.name)
        lms = poses[0]
        pts = {}
        for name, i in _MP_INDEX.items():
            lm = lms[i]
            vis = min(float(getattr(lm, "visibility", 1.0) or 0.0), float(getattr(lm, "presence", 1.0) or 1.0))
            pts[name] = (float(lm.x) * w, float(lm.y) * h, vis)
        return BodyPoints((w, h), pts, len(poses), self.name)


class SyntheticLocator:
    """Exact body points of the synthetic mannequins in backend/synthetic_images.py (tests and red-team fixtures;
    the detector is not exercised). The live evaluation covers detection on a real photo."""

    name = "synthetic-exact-points"

    def __init__(self, variant: int = 0):
        self.variant = variant

    def locate(self, im: Image.Image) -> BodyPoints:
        from backend import synthetic_images as S
        return BodyPoints(im.size, S.body_points(self.variant, im.size), 1, self.name)


# =============================================================================
# Regions per category
# =============================================================================
def _mid(a, b):
    return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)


def _dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _capsule(d: ImageDraw.ImageDraw, a, b, width: float, fill=255):
    r = width / 2
    d.line([a, b], fill=fill, width=max(1, int(round(width))))
    for x, y in (a, b):
        d.ellipse((x - r, y - r, x + r, y + r), fill=fill)


def _need(bp: BodyPoints, names, reason: str):
    missing = [n for n in names if not bp.ok(n)]
    if missing:
        raise RegionError(reason, "not visible: " + ", ".join(missing))


def _torso_unit(bp: BodyPoints) -> float:
    sh = _mid(bp.xy("left_shoulder"), bp.xy("right_shoulder"))
    hp = _mid(bp.xy("left_hip"), bp.xy("right_hip"))
    return max(1.0, _dist(sh, hp))


def _arm_mask(bp: BodyPoints, size, T: float) -> Image.Image:
    m = Image.new("L", size, 0)
    d = ImageDraw.Draw(m)
    for side in ("left", "right"):
        if not bp.ok(f"{side}_shoulder") or not bp.ok(f"{side}_elbow"):
            continue
        _capsule(d, bp.xy(f"{side}_shoulder"), bp.xy(f"{side}_elbow"), 0.32 * T)
        if bp.ok(f"{side}_wrist"):
            _capsule(d, bp.xy(f"{side}_elbow"), bp.xy(f"{side}_wrist"), 0.28 * T)
    return m


def _face_mask(bp: BodyPoints, size, T: Optional[float]) -> Image.Image:
    m = Image.new("L", size, 0)
    if not bp.ok("nose"):
        return m
    nx, ny = bp.xy("nose")
    if bp.ok("left_ear") and bp.ok("right_ear"):
        rx = 0.62 * _dist(bp.xy("left_ear"), bp.xy("right_ear"))
    elif bp.ok("left_eye") and bp.ok("right_eye"):
        rx = 1.25 * _dist(bp.xy("left_eye"), bp.xy("right_eye"))
    else:
        rx = 0.2 * (T or 100)
    ry = 1.3 * rx
    ImageDraw.Draw(m).ellipse((nx - rx, ny - 0.95 * ry, nx + rx, ny + 1.05 * ry), fill=255)
    return m


def _sub(a: Image.Image, b: Image.Image) -> Image.Image:
    return Image.fromarray(np.where(np.asarray(b) > 0, 0, np.asarray(a)).astype(np.uint8), "L")


def _footwear(bp: BodyPoints, size) -> Image.Image:
    names = [f"{s}_{p}" for s in ("left", "right") for p in ("ankle", "heel", "foot")]
    _need(bp, names, "region_feet")
    T = _torso_unit(bp) if all(bp.ok(n) for n in ("left_shoulder", "right_shoulder", "left_hip", "right_hip")) \
        else _dist(bp.xy("left_ankle"), bp.xy("right_ankle")) * 1.6
    m = Image.new("L", size, 0)
    d = ImageDraw.Draw(m)
    for s in ("left", "right"):
        a, hl, f = bp.xy(f"{s}_ankle"), bp.xy(f"{s}_heel"), bp.xy(f"{s}_foot")
        foot_len = max(_dist(hl, f), _dist(a, f))
        w = max(0.2 * T, 0.75 * foot_len)
        collar = (a[0], a[1] - 0.08 * T)
        for p, q in ((collar, a), (a, hl), (a, f), (hl, f)):
            _capsule(d, p, q, w)
    return m


def _bottoms(bp: BodyPoints, size) -> Image.Image:
    _need(bp, [f"{s}_{p}" for s in ("left", "right") for p in ("hip", "knee", "ankle")], "region_legs")
    if all(bp.ok(n) for n in ("left_shoulder", "right_shoulder")):
        T = _torso_unit(bp)
    else:
        T = _dist(_mid(bp.xy("left_hip"), bp.xy("right_hip")), _mid(bp.xy("left_knee"), bp.xy("right_knee"))) * 1.15
    m = Image.new("L", size, 0)
    d = ImageDraw.Draw(m)
    lh, rh = bp.xy("left_hip"), bp.xy("right_hip")
    hip_y = (lh[1] + rh[1]) / 2
    x0, x1 = min(lh[0], rh[0]) - 0.24 * T, max(lh[0], rh[0]) + 0.24 * T
    waist_y = hip_y - 0.24 * T
    d.polygon([(x0 + 0.04 * T, waist_y), (x1 - 0.04 * T, waist_y), (x1, hip_y + 0.2 * T), (x0, hip_y + 0.2 * T)],
              fill=255)
    for s in ("left", "right"):
        _capsule(d, bp.xy(f"{s}_hip"), bp.xy(f"{s}_knee"), 0.46 * T)
        _capsule(d, bp.xy(f"{s}_knee"), bp.xy(f"{s}_ankle"), 0.36 * T)
    # not the feet: nothing below the lower ankle (+ a hem allowance)
    cut = max(bp.xy("left_ankle")[1], bp.xy("right_ankle")[1]) + 0.03 * T
    d.rectangle((0, cut, size[0], size[1]), fill=0)
    return m


def _tops(bp: BodyPoints, size) -> Image.Image:
    _need(bp, ["left_shoulder", "right_shoulder", "left_hip", "right_hip"], "region_torso")
    T = _torso_unit(bp)
    ls, rs, lh, rh = (bp.xy(n) for n in ("left_shoulder", "right_shoulder", "left_hip", "right_hip"))
    sh_y, hip_y = (ls[1] + rs[1]) / 2, (lh[1] + rh[1]) / 2
    sx0, sx1 = min(ls[0], rs[0]), max(ls[0], rs[0])
    hx0, hx1 = min(lh[0], rh[0]), max(lh[0], rh[0])
    top_y, bottom_y = sh_y - 0.14 * T, hip_y + 0.24 * T
    m = Image.new("L", size, 0)
    d = ImageDraw.Draw(m)
    d.polygon([(sx0 - 0.1 * T, top_y + 0.06 * T), (sx1 + 0.1 * T, top_y + 0.06 * T),
               (hx1 + 0.24 * T, bottom_y), (hx0 - 0.24 * T, bottom_y)], fill=255)
    cx = (sx0 + sx1) / 2
    d.rectangle((cx - 0.22 * T, top_y - 0.04 * T, cx + 0.22 * T, sh_y), fill=255)   # neckline / hood base
    m = Image.fromarray(np.maximum(np.asarray(m), np.asarray(_arm_mask(bp, size, T))), "L")
    return _sub(m, _face_mask(bp, size, T))


def _headwear(bp: BodyPoints, size) -> Image.Image:
    _need(bp, ["nose", "left_eye", "right_eye"], "region_head")
    le, re_ = bp.xy("left_eye"), bp.xy("right_eye")
    eye_y = (le[1] + re_[1]) / 2
    if bp.ok("left_ear") and bp.ok("right_ear"):
        hw = _dist(bp.xy("left_ear"), bp.xy("right_ear")) * 1.1
    else:
        hw = _dist(le, re_) / 0.42
    cx = (le[0] + re_[0]) / 2
    brow_y = eye_y - 0.17 * hw                     # eyebrows: the face below them is never in the region
    if eye_y - 0.6 * hw < 0:                       # the crown is cut off by the top edge of the photo
        raise RegionError("region_head", "top of the head is outside the photo")
    top = max(0.0, eye_y - 0.95 * hw)              # crown + cap height
    m = Image.new("L", size, 0)
    d = ImageDraw.Draw(m)
    d.rounded_rectangle((cx - 0.74 * hw, top, cx + 0.74 * hw, brow_y), radius=0.45 * hw, fill=255)
    return m


def _bags(bp: BodyPoints, size) -> Image.Image:
    """Shoulder-strap bands + a zone beside the body (repo owner decision 2026-11-29). The only category in which
    clothing can change, and only under the straps; the arms and torso are kept out of the side zone."""
    _need(bp, ["left_shoulder", "right_shoulder", "left_hip", "right_hip"], "region_torso")
    T = _torso_unit(bp)
    ls, rs, lh, rh = (bp.xy(n) for n in ("left_shoulder", "right_shoulder", "left_hip", "right_hip"))
    shw = abs(ls[0] - rs[0])
    sh_y, hip_y = (ls[1] + rs[1]) / 2, (lh[1] + rh[1]) / 2
    m = Image.new("L", size, 0)
    d = ImageDraw.Draw(m)
    xs = sorted([ls[0], rs[0]])
    for x, inward in ((xs[0], 1), (xs[1], -1)):
        _capsule(d, (x + inward * 0.16 * shw, sh_y - 0.05 * T), (x + inward * 0.08 * shw, sh_y + 0.72 * T), 0.13 * T)
    straps = m.copy()
    # side zone: the side of the photo with more room
    room_left, room_right = min(xs[0], lh[0], rh[0]), size[0] - max(xs[1], lh[0], rh[0])
    side = Image.new("L", size, 0)
    sd = ImageDraw.Draw(side)
    if room_right >= room_left:
        x0 = max(xs[1], lh[0], rh[0]) + 0.04 * T
        sd.rectangle((x0, sh_y - 0.05 * T, x0 + 0.6 * shw, hip_y + 0.1 * T), fill=255)
    else:
        x1 = min(xs[0], lh[0], rh[0]) - 0.04 * T
        sd.rectangle((x1 - 0.6 * shw, sh_y - 0.05 * T, x1, hip_y + 0.1 * T), fill=255)
    torso = Image.new("L", size, 0)
    ImageDraw.Draw(torso).polygon([(xs[0], sh_y), (xs[1], sh_y), (max(lh[0], rh[0]) + 0.12 * T, hip_y + 0.1 * T),
                                   (min(lh[0], rh[0]) - 0.12 * T, hip_y + 0.1 * T)], fill=255)
    side = _sub(_sub(side, _arm_mask(bp, size, T)), torso)
    return Image.fromarray(np.maximum(np.asarray(straps), np.asarray(side)), "L")


_BUILDERS = {"footwear": _footwear, "bottoms": _bottoms, "tops": _tops, "headwear": _headwear, "bags": _bags}


def region_for(category: str, bp: BodyPoints) -> Image.Image:
    """Binary region mask (L, 0/255) in the coordinates of `bp`. Raises RegionError when the photo doesn't show it."""
    if bp.n_people == 0:
        raise RegionError("no_person")
    if bp.n_people > 1:
        raise RegionError("several_people", f"{bp.n_people} people detected")
    kind = C.TRYON_REGION_BY_CATEGORY.get(category)
    if kind is None:
        raise RegionError("region_category", f"no region defined for category {category!r}")
    m = _BUILDERS[kind](bp, bp.size)
    if not np.asarray(m).any():
        raise RegionError(C.TRYON_REGION_REASON[kind], "empty region")
    return m


# =============================================================================
# Canvas, feathering, mask hint, compositing
# =============================================================================
def output_size_for(size: tuple[int, int]) -> tuple[int, int]:
    """Output canvas matching the photo's orientation (sizes supported by the image API)."""
    w, h = size
    r = w / h
    if r < 0.85:
        return 1024, 1536
    if r > 1.18:
        return 1536, 1024
    return 1024, 1024


@dataclass
class Canvas:
    image: Image.Image                     # RGB, exactly the output size; the photo centred, padded (never cropped)
    box: tuple[int, int, int, int]         # where the photo sits on the canvas
    scale: float


def to_canvas(person: Image.Image) -> Canvas:
    W, H = output_size_for(person.size)
    s = min(W / person.width, H / person.height)
    nw, nh = max(1, round(person.width * s)), max(1, round(person.height * s))
    im = person.resize((nw, nh), Image.LANCZOS) if (nw, nh) != person.size else person.copy()
    canvas = Image.new("RGB", (W, H), C.TRYON_PAD_RGB)
    x0, y0 = (W - nw) // 2, (H - nh) // 2
    canvas.paste(im, (x0, y0))
    return Canvas(canvas, (x0, y0, x0 + nw, y0 + nh), s)


def _blur(m: Image.Image, radius: float) -> Image.Image:
    return m.filter(ImageFilter.GaussianBlur(radius)) if radius > 0 else m


def feather(region: Image.Image, box: tuple[int, int, int, int], frac: float = None) -> tuple[np.ndarray, np.ndarray]:
    """(alpha uint8, dilated bool). The region is dilated by the feather width and then softened, so the region
    itself is fully generated (alpha 255) and the edge fades out; alpha is exactly 0 beyond the feathered edge and
    outside the photo box (the padding)."""
    frac = C.TRYON_FEATHER_FRAC if frac is None else frac
    f = max(2.0, frac * region.height)
    grown = _blur(region, f / 2).point(lambda v: 255 if v > 6 else 0)          # ≈ dilation by ~f
    alpha = np.asarray(_blur(grown, f / 3), dtype=np.uint8).copy()
    alpha = np.maximum(alpha, np.asarray(region, dtype=np.uint8))
    alpha[alpha < 4] = 0
    x0, y0, x1, y1 = box
    keep = np.zeros_like(alpha, dtype=bool)
    keep[y0:y1, x0:x1] = True
    alpha[~keep] = 0
    return alpha, alpha > 0


def mask_hint_png(edit_area: np.ndarray) -> bytes:
    """Mask for the image API: fully transparent (alpha 0) where the image should be edited, opaque elsewhere
    (OpenAI SDK images.edit docstring). Guidance only: the model may not follow its exact shape."""
    h, w = edit_area.shape
    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    rgba[..., :3] = 255
    rgba[..., 3] = np.where(edit_area, 0, 255).astype(np.uint8)
    out = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(out, format="PNG", optimize=True)
    return out.getvalue()


def composite(original: Image.Image, generated: Image.Image, alpha: np.ndarray) -> Image.Image:
    """Generated pixels inside the region (feathered), the original's own bytes everywhere alpha == 0."""
    o = np.asarray(original.convert("RGB"), dtype=np.float32)
    g = np.asarray(generated.convert("RGB").resize(original.size, Image.LANCZOS) if generated.size != original.size
                   else generated.convert("RGB"), dtype=np.float32)
    a = (alpha.astype(np.float32) / 255.0)[..., None]
    out = np.clip(np.rint(o + (g - o) * a), 0, 255).astype(np.uint8)
    out[alpha == 0] = np.asarray(original.convert("RGB"), dtype=np.uint8)[alpha == 0]
    return Image.fromarray(out, "RGB")


# =============================================================================
# Checks (numpy only)
# =============================================================================
def _gray(im: Image.Image, max_edge: int) -> tuple[np.ndarray, float]:
    s = min(1.0, max_edge / max(im.size))
    if s < 1.0:
        im = im.resize((max(1, round(im.width * s)), max(1, round(im.height * s))), Image.BILINEAR)
    return np.asarray(im.convert("L"), dtype=np.float64), s


def _box(x: np.ndarray, k: int) -> np.ndarray:
    """Mean over a k x k window (edge-padded), via an integral image."""
    p = k // 2
    xp = np.pad(x, p + 1, mode="edge")
    ii = xp.cumsum(0).cumsum(1)
    s = ii[k:, k:] - ii[:-k, k:] - ii[k:, :-k] + ii[:-k, :-k]
    return s[: x.shape[0], : x.shape[1]] / (k * k)


def _stats(a: np.ndarray, b: np.ndarray, k: int = 7):
    ma, mb = _box(a, k), _box(b, k)
    va = np.maximum(_box(a * a, k) - ma * ma, 0)
    vb = np.maximum(_box(b * b, k) - mb * mb, 0)
    cov = _box(a * b, k) - ma * mb
    return ma, mb, va, vb, cov


_C1, _C2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2


def _resize_mask(m: np.ndarray, shape) -> np.ndarray:
    if m.shape == shape:
        return m
    im = Image.fromarray(m.astype(np.uint8) * 255, "L").resize((shape[1], shape[0]), Image.NEAREST)
    return np.asarray(im) > 0


def _grow(m: np.ndarray, px: float) -> np.ndarray:
    return np.asarray(_blur(Image.fromarray(m.astype(np.uint8) * 255, "L"), px / 2)) > 6


def _ring(edit_area: np.ndarray, width_px: float, gap_px: float = 8.0) -> np.ndarray:
    """Band outside the edit area, starting `gap_px` away so the check windows never straddle the edit edge."""
    return _grow(edit_area, gap_px + width_px) & ~_grow(edit_area, gap_px)


def measure(original: Image.Image, generated: Image.Image, alpha: np.ndarray, region: Image.Image,
            box: tuple[int, int, int, int]) -> dict:
    """Numbers for the three checks. `generated` is the raw model output (before compositing), at canvas size."""
    if generated.size != original.size:
        generated = generated.resize(original.size, Image.LANCZOS)
    edit_area = alpha > 0
    inside_box = np.zeros_like(edit_area)
    x0, y0, x1, y1 = box
    inside_box[y0:y1, x0:x1] = True
    go, s = _gray(original, C.TRYON_CHECK_MAX_EDGE)
    gg, _ = _gray(generated, C.TRYON_CHECK_MAX_EDGE)
    shape = go.shape
    edit_s, box_s = _resize_mask(edit_area, shape), _resize_mask(inside_box, shape)
    ma, mb, va, vb, cov = _stats(go, gg)
    ssim = ((2 * ma * mb + _C1) * (2 * cov + _C2)) / ((ma * ma + mb * mb + _C1) * (va + vb + _C2))
    outside = box_s & ~edit_s
    ssim_outside = float(ssim[outside].mean()) if outside.any() else 1.0
    # drift: share of pixels outside the region that the model changed visibly (colour, full resolution)
    o_full = np.asarray(original.convert("RGB"), dtype=np.int16)
    g_full = np.asarray(generated.convert("RGB"), dtype=np.int16)
    full_diff = np.abs(o_full - g_full).max(axis=2)
    outside_full = inside_box & ~edit_area
    drift = float((full_diff[outside_full] > C.TRYON_CHANGE_PIXEL_DELTA).mean()) if outside_full.any() else 0.0
    mean_abs_outside = float(full_diff[outside_full].mean()) if outside_full.any() else 0.0
    # boundary alignment: local structure correlation in a ring just outside the edit area, where either image has
    # texture. A flat patch against an edge correlates ~0, so a moved person (doubled edge) scores low.
    ring = _ring(edit_s, max(4.0, C.TRYON_RING_FRAC * shape[0])) & box_s
    tex = C.TRYON_TEXTURE_MIN_STD ** 2
    textured = ring & ((va > tex) | (vb > tex))
    if textured.sum() >= C.TRYON_RING_MIN_PIXELS:
        corr = cov / np.sqrt((va + 1.0) * (vb + 1.0))
        alignment, alignment_basis = float(corr[textured].mean()), int(textured.sum())
    else:
        alignment, alignment_basis = 1.0, int(textured.sum())               # nothing textured to misalign
    # region changed: in the core of the region (fully generated), share of pixels that changed visibly
    core = np.asarray(region) > 0
    core &= alpha >= 250
    if core.any():
        diff = full_diff[core]
        changed = float((diff > C.TRYON_CHANGE_PIXEL_DELTA).mean())
        mean_change = float(diff.mean())
    else:
        changed, mean_change = 0.0, 0.0
    return {"drift": round(drift, 4), "ssim_outside": round(ssim_outside, 4),
            "mean_abs_outside": round(mean_abs_outside, 2),
            "alignment": round(alignment, 4), "alignment_basis_px": alignment_basis,
            "region_changed": round(changed, 4), "region_mean_change": round(mean_change, 2),
            "edit_area_pct": round(float(edit_area[y0:y1, x0:x1].mean()) * 100, 2)}


def verdicts(m: dict) -> dict:
    """Blocking checks: alignment and region changed. Drift is reported, never blocks (compositing removes it)."""
    return {"alignment": m["alignment"] >= C.TRYON_ALIGNMENT_MIN,
            "region_changed": m["region_changed"] >= C.TRYON_REGION_CHANGED_MIN}


def outside_identical(original: Image.Image, final: Image.Image, alpha: np.ndarray) -> bool:
    """The guarantee: every pixel with alpha == 0 is the original's own value."""
    o, f = np.asarray(original.convert("RGB")), np.asarray(final.convert("RGB"))
    z = alpha == 0
    return bool(np.array_equal(o[z], f[z]))
