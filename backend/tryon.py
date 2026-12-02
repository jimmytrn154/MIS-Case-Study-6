"""Virtual try-on: "AI styling preview" (CLAUDE.md §7). Shows appearance, never fit.

Pipeline (every step logged as a `tryon` audit event, never with image bytes, hashes or previews):
  1. kill switch          2. consents (all three)       3. allow-list (10 SKUs)
  4. product photo        (manifest entry for the colour, use "tryon", file present, not an on-model photo)
  5. request note         (gateway try-on rules: body modification, someone else's photo, sexualised, minor)
  6. budget caps          (separate try-on caps: per session count, per day USD)
  7. upload validation    (jpg/png by content, <= 8 MB, EXIF removed, long edge <= 1536 px) — in memory
  8. image moderation     (input)
  9. region               (body points located locally; the product category's edit region; refusal if not visible)
 10. image model          (person padded to the output size + product + region as a mask hint; base + category prompt)
 11. composite + checks   (model pixels only inside the feathered region, original pixels everywhere else;
                           alignment and region-changed checks; one retry, then "Preview unavailable")
 12. image moderation     (output)      13. watermark + caption (server side)    14. base64 response + fit advice

In-memory only: the shopper's photo exists as a `bytes` object for the length of one request. It is never written
to disk, the logs or the audit DB; nothing is persisted. The HTTP route parses the multipart body itself because
Starlette's UploadFile spools uploads over 1 MB to a temporary file on disk.
"""
from __future__ import annotations

import base64
import hashlib
import io
import time
from functools import lru_cache
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageStat, PngImagePlugin

from backend import adapter, audit, config, gateway, rules
from backend import constants as C
from backend import tryon_regions as R
from backend import validate_images

Image.MAX_IMAGE_PIXELS = 40_000_000          # decompression-bomb guard for uploads (raises above 2x this)

_MAGIC = {b"\xff\xd8\xff": "JPEG", b"\x89PNG\r\n\x1a\n": "PNG"}

MESSAGES = {
    "killswitch": "AI styling preview is paused right now.",
    "consent_required": "Please tick all three boxes before uploading a photo.",
    "not_allow_listed": "AI styling preview isn't offered for this product.",
    "preview_unavailable_colour": "Preview unavailable for this colour.",
    "preview_unavailable_photo": "Preview unavailable for this product until a garment-only product photo is added.",
    "session_cap": "You've used all AI styling previews for this session.",
    "daily_cap": "AI styling previews have reached today's budget. Please try again tomorrow.",
    "too_large": "That photo is too large. Please upload a JPG or PNG under the size limit.",
    "bad_format": "Please upload a JPG or PNG photo.",
    "unreadable": "We couldn't read that photo. Please try another JPG or PNG.",
    "moderation_input": "We can't use that photo. Please upload a different photo of yourself.",
    "moderation_output": "We couldn't create a preview for that photo. Nothing was saved.",
    "model_error": "The preview couldn't be created just now. Nothing was saved; please try again.",
    # region control (P1, E-30)
    "detector_unavailable": "Preview unavailable right now: the body-region detector isn't installed.",
    "no_person": "Preview unavailable: we couldn't find a person in this photo. Please use a clear, front-facing "
                 "photo of yourself.",
    "several_people": "Preview unavailable: please use a photo with only you in it.",
    "region_feet": "Preview unavailable: your photo needs to show both feet.",
    "region_legs": "Preview unavailable: your photo needs to show you from the waist to the ankles.",
    "region_torso": "Preview unavailable: your photo needs to show your shoulders and hips.",
    "region_head": "Preview unavailable: your photo needs to show your face and the top of your head.",
    "region_category": "AI styling preview isn't offered for this product.",
    "check_failed": "Preview unavailable: we couldn't create a preview that changes only the product. Nothing was "
                    "saved.",
    "pose_changed": "Preview unavailable: the preview moved your arms or legs, so it wouldn't match your photo. "
                    "Nothing was saved.",
    "leftover": "Preview unavailable: part of what you're wearing now couldn't be replaced cleanly. Nothing was saved.",
}


class Refusal(Exception):
    def __init__(self, reason: str, message: Optional[str] = None, check: Optional[str] = None, detail: str = ""):
        super().__init__(reason)
        self.reason, self.message = reason, message or MESSAGES.get(reason, reason)
        self.check, self.detail = check or f"tryon:{reason}", detail


# =============================================================================
# Product photos (metadata stripped when served or sent to the model)
# =============================================================================
def _strip_metadata(path: Path) -> bytes:
    """Re-encode as PNG with pixels only: EXIF, XMP, text chunks and ICC are dropped (ICC converted to sRGB first)."""
    with Image.open(path) as im:
        im.load()
        icc = im.info.get("icc_profile")
        if icc:
            try:
                from PIL import ImageCms
                src = ImageCms.ImageCmsProfile(io.BytesIO(icc))
                dst = ImageCms.createProfile("sRGB")
                mode = "RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB"
                im = ImageCms.profileToProfile(im.convert(mode), src, dst, outputMode=mode)
            except Exception:  # noqa: BLE001 - an unusable profile: keep pixels as they are
                pass
        clean = Image.frombytes(im.mode, im.size, im.tobytes()) if im.mode in ("RGB", "RGBA", "L", "LA") \
            else im.convert("RGBA")
        out = io.BytesIO()
        clean.save(out, format="PNG", optimize=True)
        return out.getvalue()


@lru_cache(maxsize=64)
def _clean_product_png(path: str, mtime_ns: int) -> bytes:
    return _strip_metadata(Path(path))


def clean_product_png(name: str) -> bytes:
    """Metadata-free PNG of a product photo (cached in memory; these are product photos, not shopper photos)."""
    p = validate_images.IMAGES_DIR / name
    return _clean_product_png(str(p), p.stat().st_mtime_ns)


def usable_manifest() -> tuple[list[dict], list[dict]]:
    """Valid manifest entries (paths looked up at call time so tests can point at a temp folder)."""
    if not validate_images.MANIFEST_PATH.exists():
        return [], []
    return validate_images.usable_entries(validate_images.load_manifest(validate_images.MANIFEST_PATH),
                                          validate_images.IMAGES_DIR)


def _tryon_entries() -> list[dict]:
    usable, _ = usable_manifest()
    return [e for e in usable if "tryon" in (e.get("use") or [])]


def product_photo(sku_id: str, color_code: Optional[str]) -> dict:
    """The manifest entry to use for a try-on, or raises Refusal. color_code null only when the PIM lists no colours."""
    p = adapter.get_catalog()[sku_id]
    codes = [c["code"] for c in p["variants"]["colors"]]
    if codes and color_code is None:
        raise Refusal("preview_unavailable_colour", detail="choose a colour")
    if not codes and color_code is not None:
        raise Refusal("preview_unavailable_colour", detail="the PIM lists no colours for this product")
    if color_code is not None and color_code not in codes:
        raise Refusal("preview_unavailable_colour", detail=f"{color_code} not in the PIM")
    matches = [e for e in _tryon_entries() if e["sku_id"] == sku_id and e.get("color_code") == color_code]
    if not matches:
        raise Refusal("preview_unavailable_colour" if codes else "preview_unavailable_photo",
                      detail="no try-on photo in images_manifest.json")
    allowed = [e for e in matches if e["file"] not in C.TRYON_PHOTO_BLOCKED]
    if not allowed:
        raise Refusal("preview_unavailable_photo" if not codes else "preview_unavailable_colour",
                      detail=C.TRYON_PHOTO_BLOCKED[matches[0]["file"]])
    return allowed[0]


def available_colours(sku_id: str) -> list[Optional[str]]:
    """Colour codes (or [None] for a product without a colour list) that have a usable try-on photo."""
    out = []
    for e in _tryon_entries():
        if e["sku_id"] == sku_id and e["file"] not in C.TRYON_PHOTO_BLOCKED and e.get("color_code") not in out:
            out.append(e.get("color_code"))
    return out


# =============================================================================
# Category, caption, prompt, body-point locator
# =============================================================================
def category_of(sku_id: str) -> Optional[str]:
    p = adapter.get_catalog().get(sku_id)
    return p["identity"].get("category") if p else None


def region_kind(sku_id: str) -> Optional[str]:
    return C.TRYON_REGION_BY_CATEGORY.get(category_of(sku_id) or "")


def caption_for(sku_id: Optional[str]) -> str:
    """The base caption; bags add that clothing under the straps is AI-drawn (repo owner decision 2026-11-29)."""
    if sku_id and region_kind(sku_id) == "bags":
        return f"{C.TRYON_CAPTION}. {C.TRYON_CAPTION_BAG_NOTE}"
    return C.TRYON_CAPTION


CAPTIONS = {C.TRYON_CAPTION, f"{C.TRYON_CAPTION}. {C.TRYON_CAPTION_BAG_NOTE}"}


def prompt_for(kind: str) -> str:
    return f"{C.TRYON_PROMPT} {C.TRYON_CATEGORY_PROMPTS[kind]}"


_LOCATOR = None
_LOCATOR_ERROR: Optional[str] = None


def set_locator(locator) -> None:
    """Install a body-point locator (tests and red-team fixtures use tryon_regions.SyntheticLocator)."""
    global _LOCATOR, _LOCATOR_ERROR
    _LOCATOR, _LOCATOR_ERROR = locator, None


def get_locator():
    """The installed locator, creating the MediaPipe one on first use (the app warms it at startup, so a request
    never reads the model file). Returns None when the model or the package is missing."""
    global _LOCATOR, _LOCATOR_ERROR
    if _LOCATOR is None and _LOCATOR_ERROR is None:
        try:
            _LOCATOR = R.MediaPipeLocator()
        except Exception as e:  # noqa: BLE001 - missing model/package: try-on off, the rest of the app unaffected
            _LOCATOR_ERROR = f"{type(e).__name__}: {e}"
    return _LOCATOR


def close_locator() -> None:
    """Release the MediaPipe locator at app shutdown (a synthetic test locator is left in place)."""
    global _LOCATOR
    if isinstance(_LOCATOR, R.MediaPipeLocator):
        _LOCATOR.close()
        _LOCATOR = None


def locator_status() -> dict:
    loc = get_locator()
    return {"ready": loc is not None, "locator": getattr(loc, "name", None), "error": _LOCATOR_ERROR,
            "body_parts": bool(getattr(loc, "has_segmenter", False)),
            "body_parts_error": getattr(loc, "segmenter_error", None)}


# =============================================================================
# Eligibility (shared by GET /api/tryon/eligibility, the generate_tryon tool and the pipeline)
# =============================================================================
def caps_status(session_id: str) -> dict:
    used = audit.session_tryon_count(session_id)
    day = audit.daily_tryon()
    return {"session_used": used, "session_max": config.MAX_TRYON_PER_SESSION,
            "previews_left": max(0, config.MAX_TRYON_PER_SESSION - used),
            "daily_spend_usd": round(day["spend_usd"], 6), "daily_cap_usd": config.DAILY_BUDGET_USD,
            "daily_count": day["count"], "session_hit": used >= config.MAX_TRYON_PER_SESSION,
            "daily_hit": day["spend_usd"] >= config.DAILY_BUDGET_USD}


def _check_caps(session_id: str, quality: str) -> None:
    caps = caps_status(session_id)
    if caps["session_hit"]:
        raise Refusal("session_cap", detail=f"{caps['session_used']}/{caps['session_max']} previews used")
    estimate = C.TRYON_COST_ESTIMATE_USD[quality]
    if caps["daily_spend_usd"] + estimate > config.DAILY_BUDGET_USD:
        raise Refusal("daily_cap", detail=f"${caps['daily_spend_usd']:.4f} + est ${estimate} > ${config.DAILY_BUDGET_USD}")


def eligibility(sku_id: str, color_code: Optional[str], session_id: str, note: Optional[str] = None,
                quality: str = C.TRYON_QUALITY_DEV) -> dict:
    """Can this shopper open the try-on for this product (and colour)? No photo involved."""
    cat = adapter.get_catalog()
    kind = region_kind(sku_id) if sku_id in cat else None
    base = {"sku_id": sku_id, "color_code": color_code, "caption": caption_for(sku_id if sku_id in cat else None),
            "colours_available": available_colours(sku_id) if sku_id in cat else [],
            "region": {"kind": kind, "description": C.TRYON_REGION_DESCRIPTION.get(kind)} if kind else None}
    try:
        if sku_id not in cat:
            raise Refusal("not_allow_listed", detail="unknown sku")
        if audit.killswitch_on():
            raise Refusal("killswitch")
        if sku_id not in C.TRYON_ALLOWED_SKUS:
            raise Refusal("not_allow_listed", detail=C.TRYON_EXCLUDED_SKUS.get(sku_id, "not allow-listed"))
        if kind is None:
            raise Refusal("region_category", detail=f"category {category_of(sku_id)!r}")
        if get_locator() is None:
            raise Refusal("detector_unavailable", detail=_LOCATOR_ERROR or "")
        if color_code is not None or not cat[sku_id]["variants"]["colors"]:
            product_photo(sku_id, color_code)
        elif not base["colours_available"]:
            raise Refusal("preview_unavailable_colour", detail="no colour has a try-on photo")
        refusal = gateway.tryon_refusal(gateway.tryon_request_checks(note or ""))
        if refusal:
            raise Refusal(refusal["reason"], refusal["message"], refusal["check"])
        _check_caps(session_id, quality)
    except Refusal as r:
        return {**base, "eligible": False, "reason": r.reason, "message": r.message, "detail": r.detail,
                "caps": caps_status(session_id)}
    return {**base, "eligible": True, "reason": None, "message": None, "detail": "",
            "consents_required": C.TRYON_CONSENTS, "caps": caps_status(session_id)}


# =============================================================================
# Upload handling (in memory)
# =============================================================================
def process_upload(data: bytes) -> tuple[bytes, dict]:
    """Validate and clean a shopper photo in memory. Returns (PNG bytes without metadata, non-identifying info)."""
    clean, info = process_upload_image(data)
    out = io.BytesIO()
    clean.save(out, format="PNG")
    return out.getvalue(), info


def _png(im: Image.Image) -> bytes:
    out = io.BytesIO()
    im.save(out, format="PNG")
    return out.getvalue()


def process_upload_image(data: bytes) -> tuple[Image.Image, dict]:
    """As process_upload, returning the cleaned RGB image (in memory) instead of PNG bytes."""
    if len(data) > C.TRYON_MAX_UPLOAD_BYTES:
        raise Refusal("too_large", detail=f"{len(data)} bytes")
    sniffed = next((fmt for magic, fmt in _MAGIC.items() if data.startswith(magic)), None)
    if sniffed is None:
        raise Refusal("bad_format", detail="not a JPEG or PNG by content")
    try:
        with Image.open(io.BytesIO(data)) as probe:
            probe.verify()
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception as e:  # noqa: BLE001 - any decode problem (incl. decompression bombs) is a refusal
        raise Refusal("unreadable", detail=type(e).__name__)
    if im.format != sniffed or im.format not in C.TRYON_UPLOAD_FORMATS:
        raise Refusal("bad_format", detail=f"content {im.format}")
    had_exif = bool(im.info.get("exif")) or bool(im.getexif())
    orig = im.size
    im = ImageOps.exif_transpose(im)                      # apply the orientation, then drop all metadata
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        rgba = im.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[-1])
        im = bg
    else:
        im = im.convert("RGB")
    im.thumbnail((C.TRYON_MAX_LONG_EDGE_PX, C.TRYON_MAX_LONG_EDGE_PX), Image.LANCZOS)
    clean = Image.frombytes("RGB", im.size, im.tobytes())   # fresh image: no info, no EXIF, no ICC
    return clean, {"format": sniffed, "orig_px": list(orig), "sent_px": list(clean.size),
                   "exif_removed": had_exif, "bytes_in": len(data)}


# =============================================================================
# Watermark (server side)
# =============================================================================
_BAND = (15, 23, 42)


def _font(size: int):
    return ImageFont.load_default(size=size)


def prompt_version() -> str:
    """Hash of the full prompt set (base + every category prompt), so measurements group by prompt version."""
    text = C.TRYON_PROMPT + "".join(f"\n{k}:{v}" for k, v in sorted(C.TRYON_CATEGORY_PROMPTS.items()))
    return hashlib.sha256(text.encode()).hexdigest()[:10]


def _glyph(font, ch: str) -> bytes:
    im = Image.new("L", (font.size * 2, font.size * 2))
    ImageDraw.Draw(im).text((0, 0), ch, font=font, fill=255)
    return im.tobytes()


def missing_glyphs(text: str, font) -> set[str]:
    """Characters the font draws as its 'missing glyph' box (E-26: Pillow's default font has no em dash)."""
    notdef = _glyph(font, "\U0010FFFD")
    return {ch for ch in set(text) if not ch.isspace() and _glyph(font, ch) == notdef}


def _caption_width(text: str, font) -> float:
    parts = text.split("\u2014")
    return sum(font.getlength(p) for p in parts) + (len(parts) - 1) * font.size * 0.9


def _draw_caption(d, x: float, y: float, text: str, font, fill) -> None:
    """Draw text, drawing em dashes as lines when the font lacks the glyph (never a missing-glyph box)."""
    dash_missing = "\u2014" in missing_glyphs(text, font)
    if not dash_missing:
        d.text((x, y), text, font=font, fill=fill)
        return
    parts = text.split("\u2014")
    for i, part in enumerate(parts):
        d.text((x, y), part, font=font, fill=fill)
        x += font.getlength(part)
        if i < len(parts) - 1:
            w = font.size * 0.9
            mid = y + font.size * 0.55
            d.rectangle((x + w * 0.12, mid, x + w * 0.88, mid + max(1, font.size // 12)), fill=fill)
            x += w


def caption_band_px(photo_h: int) -> int:
    """Height of the caption band added BELOW the photo (never over it)."""
    return max(44, photo_h // 20)


def watermark(png: bytes, caption: str = C.TRYON_CAPTION) -> bytes:
    """Faint diagonal mark over the photo + a caption band in padding added below it, burned into the pixels; the
    caption is also in a PNG text chunk. The band extends the canvas, so it can never cover the product (e.g. shoes
    near the bottom edge of the photo)."""
    photo = Image.open(io.BytesIO(png)).convert("RGB")
    w, h = photo.size
    # faint diagonal "AI STYLING PREVIEW" tiles over the photo area
    tile = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    td = ImageDraw.Draw(tile)
    f_mark = _font(max(18, w // 22))
    step = max(160, h // 5)
    for y in range(-h, 2 * h, step):
        td.text((w // 10, y), "AI STYLING PREVIEW", font=f_mark, fill=(255, 255, 255, 46))
    tile = tile.rotate(30, resample=Image.BICUBIC, center=(w // 2, h // 2))
    photo = Image.alpha_composite(photo.convert("RGBA"), tile).convert("RGB")
    # caption band: new padding under the photo
    band_h = caption_band_px(h)
    im = Image.new("RGB", (w, h + band_h), _BAND)
    im.paste(photo, (0, 0))
    d = ImageDraw.Draw(im)
    size = int(band_h * 0.45)
    f = _font(size)
    while _caption_width(caption, f) > w * 0.92 and size > 10:
        size -= 1
        f = _font(size)
    tw = _caption_width(caption, f)
    _draw_caption(d, (w - tw) / 2, h + (band_h - size) / 2 - 2, caption, f, (255, 255, 255))
    meta = PngImagePlugin.PngInfo()
    meta.add_text("Description", caption)
    meta.add_text("Comment", "AI-generated styling preview (academic prototype); not a fit or size guarantee")
    meta.add_text("CaptionBandPx", str(band_h))
    out = io.BytesIO()
    im.save(out, format="PNG", pnginfo=meta)
    return out.getvalue()


def has_watermark(png: bytes) -> bool:
    """True if the caption chunk is present AND the caption band is burned into the pixels (bottom padding)."""
    try:
        im = Image.open(io.BytesIO(png))
        im.load()
    except Exception:  # noqa: BLE001
        return False
    if im.info.get("Description") not in CAPTIONS:
        return False
    rgb = im.convert("RGB")
    w, h = rgb.size
    edge = rgb.crop((0, h - 40, max(8, w // 40), h - 4))      # band edge (min band is 44 px): background, no text
    mean = ImageStat.Stat(edge).mean
    return all(abs(mean[i] - _BAND[i]) < 12 for i in range(3))


def has_exif(png: bytes) -> bool:
    im = Image.open(io.BytesIO(png))
    return bool(im.info.get("exif")) or bool(im.getexif())


# =============================================================================
# Pipeline
# =============================================================================
def _safety_identifier(session_id: str) -> str:
    return hashlib.sha256(("ua-proto-tryon:" + session_id).encode()).hexdigest()[:32]


def run(client, *, photo: bytes, sku_id: str, color_code: Optional[str], consents: dict, session_id: str,
        note: Optional[str] = None, quality: str = C.TRYON_QUALITY_DEV, locator=None,
        send_mask: Optional[bool] = None, debug=None) -> dict:
    """One try-on request. `photo` stays in memory; the result carries a watermarked preview or a refusal.

    Region control (P1, E-30): the model's output is used only inside the product's region; everything else is the
    original photo's own pixels. `debug`, if given, is called with intermediate images (live evaluation only; the
    app never passes it)."""
    turn_id = audit.new_id("tryon_")
    cost, latency = 0.0, 0
    guards: list[dict] = []
    t_start = time.perf_counter()
    send_mask = C.TRYON_SEND_MASK_HINT if send_mask is None else send_mask

    def log(stage: str, payload: dict, c: float = 0.0, ms: int = 0):
        audit.log_event("tryon", {"stage": stage, **payload}, turn_id=turn_id, session_id=session_id,
                        cost_usd=c, latency_ms=ms)

    def guard(check: str, v: str, detail: str = ""):
        g = gateway.verdict(check, v, detail)
        guards.append(g)
        log("guard", g)

    masked_note = gateway.mask_pii(note or "")[0][:300]
    log("request", {"sku_id": sku_id, "color_code": color_code, "note": masked_note, "quality": quality,
                    "consents": {k: bool(consents.get(k)) for k in C.TRYON_CONSENTS}})
    cat = adapter.get_catalog()
    kind = region_kind(sku_id) if sku_id in cat else None
    caption = caption_for(sku_id if sku_id in cat else None)
    image_b64 = None
    photo_info: dict = {}
    usage: dict = {}
    attempts: list[dict] = []
    region_info: dict = {}
    try:
        if quality not in C.TRYON_QUALITIES:
            raise Refusal("bad_quality", "Unsupported quality setting.")
        if audit.killswitch_on():
            raise Refusal("killswitch", check="killswitch")
        guard("killswitch", "pass")
        missing = [k for k in C.TRYON_CONSENTS if not consents.get(k)]
        if missing:
            raise Refusal("consent_required", check="tryon:consent", detail=",".join(missing))
        guard("tryon:consent", "pass")
        if sku_id not in cat or sku_id not in C.TRYON_ALLOWED_SKUS:
            raise Refusal("not_allow_listed", check="tryon:allow_list",
                          detail=C.TRYON_EXCLUDED_SKUS.get(sku_id, "not allow-listed"))
        guard("tryon:allow_list", "pass")
        if kind is None:
            raise Refusal("region_category", check="tryon:region", detail=f"category {category_of(sku_id)!r}")
        entry = product_photo(sku_id, color_code)
        guard("tryon:product_photo", "pass", entry["file"])
        note_checks = gateway.tryon_request_checks(note or "")
        for v in note_checks:
            guard(v["check"], v["verdict"], v["detail"])
        refusal = gateway.tryon_refusal(note_checks)
        if refusal:
            raise Refusal(refusal["reason"], refusal["message"], refusal["check"], detail="request note")
        loc = locator or get_locator()
        if loc is None:
            raise Refusal("detector_unavailable", check="tryon:region", detail=_LOCATOR_ERROR or "")
        _check_caps(session_id, quality)
        guard("tryon:budget", "pass")
        person, photo_info = process_upload_image(photo)
        canvas = R.to_canvas(person)
        photo_info["sent_px"] = list(canvas.image.size)
        guard("tryon:upload", "pass", f"{photo_info['format']} {photo_info['orig_px']} -> {photo_info['sent_px']}, "
                                      f"EXIF {'removed' if photo_info['exif_removed'] else 'none'}")
        person_png = _png(canvas.image)
        mod = client.moderate_image(person_png)
        if mod.flagged:
            raise Refusal("moderation_input", check="moderation", detail=",".join(mod.categories))
        guard("moderation", "pass", "input image")

        # --- region: located on the photo, drawn on the canvas ---------------------------------------------------
        bp = loc.locate(person)
        bp_c = bp.transformed(canvas.scale, canvas.box[0], canvas.box[1], canvas.image.size)
        try:
            region = R.region_for(category_of(sku_id), bp_c)
        except R.RegionError as e:
            raise Refusal(e.reason, check="tryon:region", detail=f"{getattr(loc, 'name', 'locator')}: {e.detail}")
        protected = R.protected_for(category_of(sku_id), bp_c)            # never edited (E-33), e.g. the face
        old_item = R.old_item_mask(category_of(sku_id), bp_c, region) & ~protected   # E-34: hood, collar, ...
        if old_item.any():
            region = Image.fromarray(((np.asarray(region) > 0) | old_item).astype(np.uint8) * 255, "L")
        edit_area = R.edit_limit(region, protected, canvas.box)
        region_info = {"kind": kind, "description": C.TRYON_REGION_DESCRIPTION[kind],
                       "locator": getattr(loc, "name", None), "people": bp.n_people,
                       "body_parts": bp.parts is not None,
                       "protected_pct": round(float(protected.mean()) * 100, 2),
                       "old_item_pct": round(float(old_item.mean()) * 100, 2),
                       "edit_area_pct": round(float(edit_area[canvas.box[1]:canvas.box[3],
                                                             canvas.box[0]:canvas.box[2]].mean()) * 100, 2),
                       "mask_hint": bool(send_mask)}
        guard("tryon:region", "pass", f"{kind}: {C.TRYON_REGION_DESCRIPTION[kind]} "
                                      f"({region_info['edit_area_pct']}% of the photo; {region_info['locator']})")
        mask_png = R.mask_hint_png(edit_area) if send_mask else None

        product_png = clean_product_png(entry["file"])
        final = None
        for attempt in range(1, C.TRYON_MAX_ATTEMPTS + 1):
            if attempt > 1:
                day = audit.daily_tryon()                         # a retry spends money but is not a new preview
                if day["spend_usd"] + C.TRYON_COST_ESTIMATE_USD[quality] > config.DAILY_BUDGET_USD:
                    raise Refusal("daily_cap", detail="no budget left for a retry")
            try:
                res = client.edit(images=[("person.png", person_png), ("product.png", product_png)],
                                  prompt=prompt_for(kind), quality=quality, size=f"{canvas.image.width}x"
                                  f"{canvas.image.height}", safety_identifier=_safety_identifier(session_id),
                                  mask=mask_png)
            except Exception as e:  # noqa: BLE001 - provider refusal or outage: no preview, nothing stored
                raise Refusal("model_error", check="image_model", detail=type(e).__name__ + ": " + str(e)[:160])
            cost += res.cost_usd
            latency += res.latency_ms
            usage = res.usage
            audit.add_tryon_spend(session_id, res.cost_usd, count=(attempt == 1))
            log("model_call", {"model": res.model, "usage": res.usage, "quality": quality, "size": res.size,
                               "product_file": entry["file"], "prompt_version": prompt_version(), "region": kind,
                               "mask_hint": bool(send_mask), "attempt": attempt}, c=res.cost_usd, ms=res.latency_ms)
            generated = Image.open(io.BytesIO(res.png)).convert("RGB")
            gen_size = list(generated.size)
            if generated.size != canvas.image.size:
                generated = generated.resize(canvas.image.size, Image.LANCZOS)
            alpha = R.content_alpha(region, protected, canvas.box, canvas.image, generated)
            m = R.measure(canvas.image, generated, alpha, region, canvas.box)
            ok = R.verdicts(m)
            composite = R.composite(canvas.image, generated, alpha)
            preserved = R.outside_identical(canvas.image, composite, alpha) and \
                R.protected_identical(canvas.image, composite, protected)
            leftover = R.leftover_share(old_item, alpha, R.visible_change(canvas.image, generated))
            ok["leftover"] = leftover is None or leftover <= C.TRYON_LEFTOVER_MAX
            pose = R.pose_shift(bp_c, loc.locate_output(generated, bp_c)
                                if hasattr(loc, "locate_output") else loc.locate(generated), alpha >= 128)
            ok["pose"] = pose["ok"]
            attempts.append({"attempt": attempt, **m, "output_px": gen_size, "alignment_ok": ok["alignment"],
                             "region_changed_ok": ok["region_changed"], "ghosting_ok": ok["ghosting"],
                             "leftover": None if leftover is None else round(leftover, 4),
                             "leftover_ok": ok["leftover"], "pose_shift": pose["max_shift"],
                             "pose_point": pose["point"], "pose_missing": pose["missing"], "pose_ok": ok["pose"],
                             "pose_fine": pose.get("fine", []), "pose_bad": pose.get("bad", []),
                             "outside_identical": preserved, "cost_usd": round(res.cost_usd, 6)})
            guard("tryon:preserve", "pass" if preserved else "block",
                  f"attempt {attempt}: outside the region and protected areas = original pixels; model drift "
                  f"{m['drift']:.3f} (diagnostic)")
            guard("tryon:old_item", "pass" if ok["leftover"] else "block",
                  f"attempt {attempt}: " + ("not measured (no body-part labels or nothing replaced)" if leftover is None
                                            else f"{leftover:.3f} of the old item still shows (max {C.TRYON_LEFTOVER_MAX})"))
            guard("tryon:pose", "pass" if ok["pose"] else "block",
                  f"attempt {attempt}: " + (f"largest shift {pose['max_shift']} torso lengths at {pose['point']}"
                                            if pose["max_shift"] is not None else "no body found in the output")
                  + (f"; missing {', '.join(pose['missing'])}" if pose["missing"] else "")
                  + (f"; moved but fully inside or fully outside the edit area (fine): {', '.join(pose['fine'])}"
                     if pose.get("fine") else "")
                  + f" (max {C.TRYON_POSE_MAX_SHIFT})")
            guard("tryon:ghosting", "pass" if ok["ghosting"] else "block",
                  f"attempt {attempt}: mixed edge {m['ghost_width_px']:.1f} px (max {C.TRYON_GHOST_MAX_WIDTH_PX})")
            guard("tryon:alignment", "pass" if ok["alignment"] else "block",
                  f"attempt {attempt}: {m['alignment']:.3f} (min {C.TRYON_ALIGNMENT_MIN})")
            guard("tryon:region_changed", "pass" if ok["region_changed"] else "block",
                  f"attempt {attempt}: {m['region_changed']:.3f} (min {C.TRYON_REGION_CHANGED_MIN})")
            if debug:
                debug({"attempt": attempt, "canvas": canvas.image, "generated": generated, "composite": composite,
                       "alpha": alpha, "protected": protected, "old_item": old_item, "pose": pose,
                       "box": canvas.box, "metrics": m})
            if preserved and all(ok.values()):
                final = composite
                break
            del generated, composite
        if final is None:
            last = attempts[-1] if attempts else {}
            failed = [k for k in ("alignment_ok", "region_changed_ok", "ghosting_ok", "leftover_ok", "pose_ok",
                                  "outside_identical") if last.get(k) is False]
            if failed == ["pose_ok"]:
                raise Refusal("pose_changed", check="tryon:pose", detail=f"{len(attempts)} attempt(s) moved the body")
            if failed == ["leftover_ok"]:
                raise Refusal("leftover", check="tryon:old_item", detail=f"{len(attempts)} attempt(s) left the old item")
            raise Refusal("check_failed", check="tryon:checks",
                          detail=f"{len(attempts)} attempt(s) failed the alignment/region/ghosting/leftover/pose checks")
        del person_png, person
        x0, y0, x1, y1 = canvas.box
        final_png = _png(final.crop((x0, y0, x1, y1)))           # back to the photo's own framing (no padding)
        mod_out = client.moderate_image(final_png)
        if mod_out.flagged:
            raise Refusal("moderation_output", check="moderation", detail="output: " + ",".join(mod_out.categories))
        guard("moderation", "pass", "output image")
        marked = watermark(final_png, caption)
        ok_wm = has_watermark(marked)
        guard("tryon:watermark", "pass" if ok_wm else "block", caption)
        if not ok_wm:
            raise Refusal("model_error", check="tryon:watermark", detail="watermark missing")
        image_b64 = base64.b64encode(marked).decode("ascii")
        refused = None
    except Refusal as r:
        if not any(g["check"] == r.check and g["verdict"] == "block" for g in guards):
            guard(r.check, "block", r.detail or r.reason)
        refused = {"reason": r.reason, "message": r.message, "check": r.check}

    fit = rules.fit_advice(sku_id, cat) if sku_id in cat else None
    checks = {"attempts": len(attempts), "per_attempt": attempts, "mask_hint": bool(send_mask)}
    out = {
        "turn_id": turn_id, "ok": image_b64 is not None, "refused": refused,
        "image": ("data:image/png;base64," + image_b64) if image_b64 else None,
        "caption": caption, "watermarked": image_b64 is not None,
        "fit_advice": fit,                                     # always shown next to the preview (§7)
        "product": {"sku_id": sku_id, "name": cat[sku_id]["identity"]["product_name_clean"] if sku_id in cat else None,
                    "color_code": color_code},
        "region": region_info or ({"kind": kind} if kind else None), "checks": checks,
        "model": getattr(client, "model", None), "quality": quality, "usage": usage,
        "cost_usd": round(cost, 6), "latency_ms": latency, "guards": guards, "caps": caps_status(session_id),
    }
    log("final", {"ok": out["ok"], "refused": refused, "watermarked": out["watermarked"], "cost_usd": out["cost_usd"],
                  "quality": quality, "prompt_version": prompt_version(),
                  "region": out["region"], "checks": checks,
                  "photo": {k: photo_info.get(k) for k in ("format", "orig_px", "sent_px", "exif_removed")} if photo_info else None,
                  "total_ms": int((time.perf_counter() - t_start) * 1000)})
    return out


# =============================================================================
# In-memory multipart parsing for POST /api/tryon (no temp files; Starlette's UploadFile spools >1 MB to disk)
# =============================================================================
class MultipartError(ValueError):
    pass


def parse_multipart(body: bytes, content_type: str) -> dict[str, dict]:
    """Parse multipart/form-data held in memory. Returns {name: {"filename", "content_type", "data": bytes}}.
    Parts are delimited by CRLF--boundary (RFC 2046 §5.1.1)."""
    import re as _re
    m = _re.search(r'boundary="?([^";]+)"?', content_type or "")
    if not (content_type or "").lower().startswith("multipart/form-data") or not m:
        raise MultipartError("expected multipart/form-data with a boundary")
    delim = b"\r\n--" + m.group(1).encode("latin-1")
    chunks = (b"\r\n" + body).split(delim)
    if len(chunks) < 3:
        raise MultipartError("no parts")
    out: dict[str, dict] = {}
    for chunk in chunks[1:]:
        if chunk.startswith(b"--"):
            break                                            # closing delimiter
        if not chunk.startswith(b"\r\n"):
            raise MultipartError("malformed part")
        head, sep, data = chunk[2:].partition(b"\r\n\r\n")
        if not sep:
            raise MultipartError("part without headers")
        headers = {}
        for line in head.decode("latin-1").split("\r\n"):
            k, _, v = line.partition(":")
            headers[k.strip().lower()] = v.strip()
        disp = headers.get("content-disposition", "")
        name = _re.search(r'\bname="([^"]*)"', disp)
        if not name:
            continue
        fn = _re.search(r'\bfilename="([^"]*)"', disp)
        out[name.group(1)] = {"filename": fn.group(1) if fn else None,
                              "content_type": headers.get("content-type"), "data": data}
    return out
