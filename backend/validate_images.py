"""Validate backend/data/images_manifest.json against the image folder and the PIM (CLAUDE.md §9).

    python -m backend.validate_images      # prints every mismatch; exit 1 if any error

Errors break the storefront (missing file, unknown SKU/colour). Warnings are data-hygiene gaps that must be
fixed by the person who saved the image (e.g. retrieved_on), never filled in by code.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Optional

from backend import adapter
from backend import constants as C
from backend.config import DATA_DIR

MANIFEST_PATH = DATA_DIR / "images_manifest.json"
IMAGES_DIR = DATA_DIR / "images"
_EXT_FORMAT = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}


def load_manifest(path: Path = MANIFEST_PATH) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, list) else data.get("images", [])


def validate(manifest: Optional[list[dict]] = None, images_dir: Path = IMAGES_DIR) -> dict:
    from PIL import Image
    entries = load_manifest() if manifest is None else manifest
    cat = adapter.get_catalog()
    errors, warnings = [], []
    files_on_disk = {p.name for p in images_dir.iterdir() if p.is_file() and not p.name.startswith(".")} if images_dir.exists() else set()
    referenced, seen = set(), set()

    for i, e in enumerate(entries):
        where = f"entry {i} ({e.get('sku_id')}, {e.get('color_code')})"
        sku, code, fname = e.get("sku_id"), e.get("color_code"), e.get("file")
        key = (sku, code, fname)
        if key in seen:
            errors.append(f"{where}: duplicate entry")
        seen.add(key)
        if sku not in cat:
            errors.append(f"{where}: sku_id not in the PIM")
            continue
        p = cat[sku]
        codes = {c["code"]: c["name"] for c in p["variants"]["colors"]}
        if code is not None:
            if code not in codes:
                errors.append(f"{where}: color_code {code!r} not in {sku} variants.colors {sorted(codes)}")
            elif e.get("color_name") is not None and codes[code] is not None and e["color_name"] != codes[code]:
                errors.append(f"{where}: color_name {e['color_name']!r} != PIM {codes[code]!r}")
        elif codes:
            warnings.append(f"{where}: color_code is null but the PIM lists {len(codes)} colours")
        if not fname:
            errors.append(f"{where}: no file")
        else:
            referenced.add(fname)
            fpath = images_dir / fname
            if not fpath.is_file():
                stem_matches = sorted(f for f in files_on_disk if Path(f).stem == Path(fname).stem)
                hint = f" (on disk: {stem_matches})" if stem_matches else ""
                errors.append(f"{where}: file {fname!r} does not exist{hint}")
            else:
                try:
                    with Image.open(fpath) as im:
                        fmt, size = im.format, im.size
                    expected = _EXT_FORMAT.get(fpath.suffix.lower())
                    if expected and fmt != expected:
                        errors.append(f"{where}: {fname} is {fmt} but its extension says {expected}")
                    if max(size) < 400:
                        warnings.append(f"{where}: {fname} is only {size[0]}x{size[1]} px")
                except Exception as ex:  # noqa: BLE001 - report any unreadable file
                    errors.append(f"{where}: {fname} is not a readable image ({ex})")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", e.get("retrieved_on") or ""):
            warnings.append(f"{where}: retrieved_on missing or not YYYY-MM-DD ({e.get('retrieved_on')!r})")
        url = e.get("source_url") or ""
        if not re.match(r"^https://(www\.)?underarmour\.com/", url):
            errors.append(f"{where}: source_url is not an underarmour.com page ({url!r})")
        elif p["style_id"] not in url:
            errors.append(f"{where}: source_url does not contain style {p['style_id']}")
        if "tryon" in (e.get("use") or []) and sku not in C.TRYON_ALLOWED_SKUS:
            errors.append(f"{where}: marked for try-on but {sku} is excluded ({C.TRYON_EXCLUDED_SKUS.get(sku, 'not allow-listed')})")

    for f in sorted(files_on_disk - referenced):
        warnings.append(f"file {f!r} is on disk but not in the manifest")
    covered = {e.get("sku_id") for e in entries}
    missing = sorted(set(cat) - covered)
    if missing:
        warnings.append(f"no image entry for {missing}")
    tryon_ready = sorted({e["sku_id"] for e in entries if "tryon" in (e.get("use") or []) and
                          (images_dir / (e.get("file") or "")).is_file()})
    return {"entries": len(entries), "files_on_disk": len(files_on_disk), "errors": errors, "warnings": warnings,
            "skus_covered": len(covered & set(cat)), "tryon_ready_skus": tryon_ready}


def usable_entries(manifest: Optional[list[dict]] = None, images_dir: Path = IMAGES_DIR) -> tuple[list[dict], list[dict]]:
    """Entries the app may use: SKU in the PIM, colour code null or in that SKU's variants.colors, file present,
    and not a duplicate. Returns (usable, skipped[{entry, why}]). The manifest file itself is never changed."""
    entries = load_manifest() if manifest is None else manifest
    cat = adapter.get_catalog()
    usable, skipped, seen = [], [], set()
    for e in entries:
        sku, code, fname = e.get("sku_id"), e.get("color_code"), e.get("file")
        codes = {c["code"] for c in cat[sku]["variants"]["colors"]} if sku in cat else set()
        why = ("sku_id not in the PIM" if sku not in cat else
               "color_code not in the PIM" if code is not None and code not in codes else
               "no file" if not fname else
               "file missing" if not (images_dir / fname).is_file() else
               "duplicate" if (sku, code, fname) in seen else None)
        if why:
            skipped.append({"sku_id": sku, "color_code": code, "file": fname, "why": why})
        else:
            usable.append(e)
            seen.add((sku, code, fname))
    return usable, skipped


def main() -> int:
    r = validate()
    print(f"{r['entries']} manifest entries · {r['files_on_disk']} files on disk · {r['skus_covered']}/15 SKUs covered")
    for e in r["errors"]:
        print("ERROR  ", e)
    for w in r["warnings"]:
        print("WARN   ", w)
    print(f"try-on ready (file exists + allow-listed): {r['tryon_ready_skus']}")
    usable, skipped = usable_entries()
    print(f"served by the app: {len(usable)} entries; skipped {len(skipped)}: "
          + "; ".join(f"{x['sku_id']} {x['color_code']} {x['file']} ({x['why']})" for x in skipped))
    return 1 if r["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
