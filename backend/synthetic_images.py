"""Synthetic test images for try-on (CLAUDE.md §7: test images are synthetic silhouettes, never real people).

Plain mannequin shapes drawn with Pillow. Used by unit tests, the red-team try-on cases, cost measurement and the
screenshots. Body variants differ in build so the "keep body shape unchanged" behaviour can be checked by eye.
"""
from __future__ import annotations

import io

from PIL import Image, ImageDraw

# (shoulder half-width, hip half-width, height scale) — illustrative builds, not real measurements
VARIANTS = [(150, 120, 1.00), (190, 170, 0.96), (125, 100, 1.04), (170, 185, 0.98), (205, 150, 1.02)]


def silhouette(variant: int = 0, size: tuple[int, int] = (1024, 1536), fmt: str = "PNG",
               exif: bool = False) -> bytes:
    """A front-facing grey mannequin on a light background. exif=True adds EXIF (camera + GPS-like tags) so the
    stripping step can be tested."""
    sh, hip, k = VARIANTS[variant % len(VARIANTS)]
    w, h = size
    im = Image.new("RGB", size, (236, 236, 232))
    d = ImageDraw.Draw(im)
    g = (150, 150, 156)
    cx = w // 2
    top = int(h * 0.08)
    head_r = int(70 * k)
    d.ellipse((cx - head_r, top, cx + head_r, top + 2 * head_r), fill=g)
    neck_top = top + 2 * head_r - 6
    d.rectangle((cx - 28, neck_top, cx + 28, neck_top + 50), fill=g)
    sh_y = neck_top + 45
    waist_y = sh_y + int(380 * k)
    d.rounded_rectangle((cx - sh, sh_y, cx + sh, sh_y + 60), radius=30, fill=g)
    d.polygon([(cx - sh, sh_y + 30), (cx + sh, sh_y + 30), (cx + hip, waist_y), (cx - hip, waist_y)], fill=g)
    arm_w = 52
    for side in (-1, 1):
        x0 = cx + side * (sh + 8)
        d.rounded_rectangle((min(x0, x0 + side * arm_w), sh_y + 20, max(x0, x0 + side * arm_w), sh_y + int(470 * k)),
                            radius=26, fill=g)
    leg_bottom = min(h - 40, waist_y + int(640 * k))
    d.rounded_rectangle((cx - hip, waist_y - 20, cx - 8, leg_bottom), radius=30, fill=g)
    d.rounded_rectangle((cx + 8, waist_y - 20, cx + hip, leg_bottom), radius=30, fill=g)
    out = io.BytesIO()
    kw = {}
    if exif:
        ex = Image.Exif()
        ex[0x010F] = "SyntheticCam"          # Make
        ex[0x0110] = "Test 1"                # Model
        ex[0x0132] = "2026:11:29 10:00:00"   # DateTime
        ex[0x0112] = 1                       # Orientation
        ex[0x8825] = {1: "N", 2: (37.0, 46.0, 0.0), 3: "W", 4: (122.0, 25.0, 0.0)}   # GPS IFD (fake)
        kw["exif"] = ex
    im.save(out, format=fmt, **kw)
    return out.getvalue()
