"""Bundle the PRIVATE assets of the offline replay file (CLAUDE.md §13; repo owner decisions 2026-12-02).

    python -m backend.export_replay_assets            # → REPLAY_PRIVATE_DIR/replay_assets.json

- Product photos: every entry the app serves (validate_images.usable_entries), metadata stripped and downscaled
  (IMAGE_MAX_EDGE px JPEG). UA's photos are never committed; the replay file is for private submission only.
- Try-on previews: only fixtures written by `record_tryon` AFTER human review (all REVIEW_CHECKS confirmed). An
  unreviewed or unwatermarked preview is skipped and reported.
- Output and fixtures live in REPLAY_PRIVATE_DIR (default ~/Documents/ua-private/replay), OUTSIDE the repo; the
  script refuses a folder inside the repo. `npm run build:replay` reads the JSON at build time (vite.config.ts).
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import sys
from pathlib import Path

from PIL import Image

from backend import config, tryon
from backend.record_tryon import PRIVATE_DIR, REVIEW_CHECKS

IMAGE_MAX_EDGE = 640      # px, product photos in the replay file
PREVIEW_MAX_EDGE = 1024   # px, try-on previews (watermark and caption band are burned in)
SOURCE_MAX_EDGE = 1024    # px, the consenting team member's photo (compare slider)


def _jpeg_data_url(img: Image.Image, max_edge: int, quality: int = 82) -> str:
    im = img.convert("RGB")
    im.thumbnail((max_edge, max_edge))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=quality, optimize=True)          # new file: no EXIF/XMP/ICC carried over
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def product_images() -> dict[str, str]:
    usable, _ = tryon.usable_manifest()                              # paths looked up at call time
    out: dict[str, str] = {}
    for e in usable:
        if e["file"] in out:
            continue
        clean = tryon.clean_product_png(e["file"])                       # same metadata stripping as the app
        out[e["file"]] = _jpeg_data_url(Image.open(io.BytesIO(clean)), IMAGE_MAX_EDGE)
    return out


def reviewed_previews(folder: Path) -> tuple[list[dict], list[str]]:
    previews, skipped = [], []
    if not folder.is_dir():
        return previews, skipped
    for meta_path in sorted(folder.glob("UA-*.json")):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        png_path = meta_path.with_suffix(".png")
        review = meta.get("human_review") or {}
        if review.get("confirmed") != list(REVIEW_CHECKS) or not review.get("reviewer"):
            skipped.append(f"{meta_path.name}: not confirmed in human review")
            continue
        if not png_path.is_file() or not tryon.has_watermark(png_path.read_bytes()):
            skipped.append(f"{meta_path.name}: preview missing or not watermarked")
            continue
        src = folder / (meta.get("source_photo") or "")
        result = {k: meta.get(k) for k in ("caption", "fit_advice", "region", "quality", "model", "cost_usd",
                                           "turn_id", "checks")}
        result.update({"ok": True, "refused": None, "watermarked": True,
                       "product": {"sku_id": meta["sku_id"], "name": meta.get("product"), "color_code": meta["color_code"]}})
        previews.append({
            "sku_id": meta["sku_id"], "color_code": meta["color_code"],
            "image": _jpeg_data_url(Image.open(png_path), PREVIEW_MAX_EDGE, 88),
            "source_photo": _jpeg_data_url(Image.open(src), SOURCE_MAX_EDGE, 85) if src.is_file() and meta.get("source_photo") else None,
            "result": result, "human_review": review,
        })
    return previews, skipped


def export(private_dir: Path = PRIVATE_DIR) -> dict:
    private_dir = Path(private_dir).expanduser()
    if config.inside_repo(private_dir):
        raise SystemExit("REPLAY_PRIVATE_DIR must be outside the repo (product photos and previews are never committed)")
    private_dir.mkdir(parents=True, exist_ok=True)
    images = product_images()
    previews, skipped = reviewed_previews(private_dir / "tryon")
    out = private_dir / "replay_assets.json"
    out.write_text(json.dumps({"images": images, "tryon": previews}), encoding="utf-8")
    return {"file": str(out), "bytes": out.stat().st_size, "images": len(images), "tryon_previews": len(previews),
            "skipped": skipped}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--private-dir", type=Path, default=PRIVATE_DIR)
    r = export(ap.parse_args().private_dir)
    print(f"wrote {r['file']} ({r['bytes'] / 1e6:.1f} MB): {r['images']} product photos, "
          f"{r['tryon_previews']} reviewed try-on previews")
    for s in r["skipped"]:
        print("  skipped", s)
    return 0


if __name__ == "__main__":
    sys.exit(main())
