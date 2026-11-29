"""Record try-on replay fixtures (CLAUDE.md §7) and measure the cost per preview.

Replay recordings (one consenting team member only; written consent kept outside the repo):

    python -m backend.record_tryon --photo /path/outside/repo/me.jpg --consent-ref CONSENT-2026-001

  - the photo must live OUTSIDE the repo; it is read once and processed in memory by the normal pipeline
  - only the watermarked preview (PNG) + metadata JSON are written to frontend/replay/fixtures/tryon/
  - an output without the watermark, or with EXIF, is refused and nothing is written
  - quality: medium (repo owner decision 2026-11-29)

Cost measurement on synthetic silhouettes (never real people):

    python -m backend.record_tryon --measure low --n 5
    python -m backend.record_tryon --measure medium --n 3 --save-dir /some/scratch/dir   # optional, outside repo
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from backend import audit, config, tryon
from backend import constants as C
from backend import synthetic_images as S
from backend.tryon_regions import SyntheticLocator

FIXTURES = config.REPO_ROOT / "frontend" / "replay" / "fixtures" / "tryon"
ALL_CONSENTS = {k: True for k in C.TRYON_CONSENTS}


def _outside_repo(p: Path) -> bool:
    try:
        p.resolve().relative_to(config.REPO_ROOT.resolve())
        return False
    except ValueError:
        return True


def targets(skus: list[str] | None) -> list[tuple[str, str | None]]:
    out = []
    for sku in skus or C.TRYON_ALLOWED_SKUS:
        colours = tryon.available_colours(sku)
        if colours:
            out.append((sku, colours[0]))
    return out


def record(client, photo: bytes, consent_ref: str, skus: list[str] | None, quality: str) -> list[dict]:
    if not re.fullmatch(r"[A-Za-z0-9._-]{3,40}", consent_ref):
        raise SystemExit("--consent-ref must be a short id (letters, digits, . _ -)")
    FIXTURES.mkdir(parents=True, exist_ok=True)
    written = []
    for i, (sku, colour) in enumerate(targets(skus)):
        res = tryon.run(client, photo=photo, sku_id=sku, color_code=colour, consents=ALL_CONSENTS,
                        session_id=f"record-{consent_ref}-{i:02d}", quality=quality)
        if not res["ok"]:
            print(f"  {sku} {colour}: refused ({res['refused']['reason']}); nothing written")
            continue
        png = base64.b64decode(res["image"].split(",", 1)[1])
        if not tryon.has_watermark(png) or tryon.has_exif(png):
            print(f"  {sku} {colour}: output failed the watermark/EXIF check; nothing written")
            continue
        name = f"{sku}_{colour or 'nocolour'}"
        (FIXTURES / f"{name}.png").write_bytes(png)
        meta = {"sku_id": sku, "color_code": colour, "product": res["product"]["name"], "caption": res["caption"],
                "watermarked": True, "quality": quality, "model": res["model"], "cost_usd": res["cost_usd"],
                "consent_ref": consent_ref, "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "fit_advice": res["fit_advice"], "turn_id": res["turn_id"]}
        (FIXTURES / f"{name}.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        written.append(meta)
        print(f"  {sku} {colour}: wrote {name}.png (${res['cost_usd']:.4f})")
    return written


def measure(client, quality: str, n: int, save_dir: Path | None) -> dict:
    skus = targets(None)
    for i in range(n):
        sku, colour = skus[i % len(skus)]
        res = tryon.run(client, photo=S.silhouette(i), sku_id=sku, color_code=colour, consents=ALL_CONSENTS,
                        session_id=f"measure-{quality}-{datetime.now(timezone.utc):%H%M%S}-{i}", quality=quality,
                        locator=SyntheticLocator(i))           # mannequins: exact body points, detector skipped
        status = "ok" if res["ok"] else f"refused {res['refused']['reason']}"
        print(f"  {i + 1}/{n} {sku} {colour} silhouette#{i}: {status} ${res['cost_usd']:.4f} {res['latency_ms']} ms "
              f"usage={res['usage']}")
        if save_dir and res["ok"]:
            (save_dir / f"preview_{quality}_{i}_{sku}.png").write_bytes(base64.b64decode(res["image"].split(",", 1)[1]))
    return audit.tryon_cost_summary(tryon.prompt_version())


def main() -> int:
    from backend.llm import OpenAIImageClient
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--photo", type=Path, help="consenting team member's photo (must be outside the repo)")
    ap.add_argument("--consent-ref", help="id of the signed consent form (kept outside the repo)")
    ap.add_argument("--sku", action="append", dest="skus")
    ap.add_argument("--quality", default=C.TRYON_QUALITY_RECORDING, choices=C.TRYON_QUALITIES)
    ap.add_argument("--measure", choices=C.TRYON_QUALITIES, help="measure cost per preview on synthetic silhouettes")
    ap.add_argument("--n", type=int, default=5)
    ap.add_argument("--save-dir", type=Path, help="(measure only) save previews here; must be outside the repo")
    a = ap.parse_args()
    audit.ensure_configured()
    client = OpenAIImageClient()
    if a.measure:
        if a.save_dir and not _outside_repo(a.save_dir):
            raise SystemExit("--save-dir must be outside the repo")
        s = measure(client, a.measure, a.n, a.save_dir)
        print(json.dumps(s, indent=1))
        return 0
    if not a.photo or not a.consent_ref:
        ap.error("--photo and --consent-ref are required for a recording")
    if not _outside_repo(a.photo):
        raise SystemExit("the source photo must be outside the repo (it must never be committed)")
    photo = a.photo.read_bytes()
    written = record(client, photo, a.consent_ref, a.skus, a.quality)
    del photo
    print(f"wrote {len(written)} preview(s) to {FIXTURES.relative_to(config.REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
