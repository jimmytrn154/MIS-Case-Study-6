"""Record try-on replay fixtures (CLAUDE.md §7) and measure the cost per preview.

Replay recordings (one consenting team member only; written consent kept outside the repo):

    python -m backend.record_tryon --photo ~/Documents/ua-private/me.png --consent-ref CONSENT-2026-001 --reviewer "Name"

  - the photo must live OUTSIDE the repo; it is read once and processed in memory by the normal pipeline
  - fixtures go to the private folder REPLAY_PRIVATE_DIR/tryon (default ~/Documents/ua-private/replay/tryon),
    OUTSIDE the repo and never committed (repo owner decision 2026-12-02): per product the watermarked preview
    (PNG) + metadata JSON, and once per recording a downscaled, EXIF-free copy of the photo (source_<ref>.jpg) for
    the replay compare slider. `python -m backend.export_replay_assets` bundles them for `npm run build:replay`.
  - an output without the watermark, or with EXIF, is refused and nothing is written
  - human review (repo owner decision 2026-12-02): each preview is shown next to the photo, and the reviewer must
    confirm all three checks (REVIEW_CHECKS) before its fixture is written. Any "no" discards it. Needs a terminal:
    nothing is ever approved automatically. --reviewer names who reviewed (stored in the fixture's metadata).
  - quality: medium (repo owner decision 2026-11-29)

Cost measurement on synthetic silhouettes (never real people):

    python -m backend.record_tryon --measure low --n 5
    python -m backend.record_tryon --measure medium --n 3 --save-dir /some/scratch/dir   # optional, outside repo
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from backend import audit, config, tryon
from backend import constants as C
from backend import synthetic_images as S
from backend.tryon_regions import SyntheticLocator

PRIVATE_DIR = Path(os.getenv("REPLAY_PRIVATE_DIR") or (Path.home() / "Documents" / "ua-private" / "replay")).expanduser()
FIXTURES = PRIVATE_DIR / "tryon"
SOURCE_MAX_EDGE = 1024   # px; display copy for the replay compare slider
ALL_CONSENTS = {k: True for k in C.TRYON_CONSENTS}

# Human review before a fixture is written (repo owner decision 2026-12-02). All three must be confirmed.
REVIEW_CHECKS = (
    "identity preserved (same person, face, hair, body shape)",
    "outfit unchanged outside the region",
    "no added garments",
)


def _outside_repo(p: Path) -> bool:
    return not config.inside_repo(p)          # case-insensitive, symlink- and ~-aware (config.inside_repo)


def targets(skus: list[str] | None) -> list[tuple[str, str | None]]:
    out = []
    for sku in skus or C.TRYON_ALLOWED_SKUS:
        colours = tryon.available_colours(sku)
        if colours:
            out.append((sku, colours[0]))
    return out


def source_copy(photo: bytes) -> bytes:
    """The photo as the pipeline sees it (EXIF removed, orientation applied), downscaled for display only."""
    im, _ = tryon.process_upload_image(photo)
    im = im.convert("RGB")
    im.thumbnail((SOURCE_MAX_EDGE, SOURCE_MAX_EDGE))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def side_by_side(photo: bytes, preview: bytes) -> bytes:
    """The photo (left) and the watermarked preview (right), same height, for the reviewer."""
    from PIL import Image
    a = Image.open(io.BytesIO(photo)).convert("RGB")
    b = Image.open(io.BytesIO(preview)).convert("RGB")
    h = b.height
    a = a.resize((round(a.width * h / a.height), h))
    out = Image.new("RGB", (a.width + b.width + 16, h), (255, 255, 255))
    out.paste(a, (0, 0))
    out.paste(b, (a.width + 16, 0))
    buf = io.BytesIO()
    out.save(buf, format="PNG")
    return buf.getvalue()


def interactive_review(photo: bytes, preview: bytes, label: str, region: str) -> dict | None:
    """Show the photo next to the preview and ask for each REVIEW_CHECKS item. Returns the confirmed checks, or None
    if any answer is not "y". The comparison image is written to a private temp folder outside the repo, opened in
    the system viewer, and deleted after the answers."""
    if not sys.stdin.isatty():
        raise SystemExit("human review needs an interactive terminal; nothing is approved automatically")
    tmp = Path(tempfile.mkdtemp(prefix="tryon-review-"))
    try:
        view = tmp / "review.png"
        view.write_bytes(side_by_side(photo, preview))
        opener = "open" if sys.platform == "darwin" else "xdg-open"
        if shutil.which(opener):
            subprocess.run([opener, str(view)], check=False)
        print(f"\n  Review {label} (left: your photo, right: preview; editable region: {region})\n  image: {view}")
        confirmed = []
        for check in REVIEW_CHECKS:
            ans = input(f"    Confirm \"{check}\"? [y/N] ").strip().lower()
            if ans != "y":
                return None
            confirmed.append(check)
        return {"confirmed": confirmed}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def record(client, photo: bytes, consent_ref: str, skus: list[str] | None, quality: str, *,
           reviewer: str, review=interactive_review) -> list[dict]:
    """Generate, review and write fixtures. `review(photo, preview_png, label, region)` returns {"confirmed": [...]}
    with every REVIEW_CHECKS item, or None to discard (tests pass a stub; the CLI asks in the terminal)."""
    if not re.fullmatch(r"[A-Za-z0-9._-]{3,40}", consent_ref):
        raise SystemExit("--consent-ref must be a short id (letters, digits, . _ -)")
    if not re.fullmatch(r"[A-Za-z0-9 ._-]{2,40}", reviewer or ""):
        raise SystemExit("--reviewer must name who reviews the previews (2-40 letters, digits, space . _ -)")
    if config.inside_repo(FIXTURES):
        raise SystemExit("try-on fixtures must be written outside the repo (REPLAY_PRIVATE_DIR)")
    source_name = f"source_{consent_ref}.jpg"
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
        region = (res.get("region") or {}).get("description") or (res.get("region") or {}).get("kind") or "?"
        verdict = review(photo, png, f"{sku} {colour}", region)
        if not verdict or list(verdict.get("confirmed") or []) != list(REVIEW_CHECKS):
            print(f"  {sku} {colour}: not confirmed in review; nothing written")
            continue
        name = f"{sku}_{colour or 'nocolour'}"
        if not (FIXTURES / source_name).exists():
            (FIXTURES / source_name).write_bytes(source_copy(photo))
        (FIXTURES / f"{name}.png").write_bytes(png)
        meta = {"sku_id": sku, "color_code": colour, "product": res["product"]["name"], "caption": res["caption"],
                "watermarked": True, "quality": quality, "model": res["model"], "cost_usd": res["cost_usd"],
                "consent_ref": consent_ref, "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "region": res.get("region"), "fit_advice": res["fit_advice"], "turn_id": res["turn_id"],
                "source_photo": source_name, "checks": res.get("checks"),
                "human_review": {"reviewer": reviewer, "confirmed": list(REVIEW_CHECKS),
                                 "reviewed_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}}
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
    ap.add_argument("--reviewer", help="who reviews each preview before its fixture is written (required to record)")
    ap.add_argument("--sku", action="append", dest="skus")
    ap.add_argument("--quality", default=C.TRYON_QUALITY_RECORDING, choices=C.TRYON_QUALITIES)
    ap.add_argument("--measure", choices=C.TRYON_QUALITIES, help="measure cost per preview on synthetic silhouettes")
    ap.add_argument("--n", type=int, default=5)
    ap.add_argument("--save-dir", type=Path, help="(measure only) save previews here; must be outside the repo")
    a = ap.parse_args()
    # Path checks first: nothing is read, configured or paid for when a path is inside the repo.
    if a.photo is not None and not _outside_repo(a.photo):
        raise SystemExit("the source photo must be outside the repo (it must never be committed)")
    if a.save_dir and not _outside_repo(a.save_dir):
        raise SystemExit("--save-dir must be outside the repo")
    audit.ensure_configured()
    client = OpenAIImageClient()
    if a.measure:
        s = measure(client, a.measure, a.n, a.save_dir)
        print(json.dumps(s, indent=1))
        return 0
    if not a.photo or not a.consent_ref or not a.reviewer:
        ap.error("--photo, --consent-ref and --reviewer are required for a recording")
    photo = a.photo.expanduser().read_bytes()
    written = record(client, photo, a.consent_ref, a.skus, a.quality, reviewer=a.reviewer)
    del photo
    print(f"wrote {len(written)} preview(s) to {FIXTURES}")   # private folder, outside the repo
    return 0


if __name__ == "__main__":
    sys.exit(main())
