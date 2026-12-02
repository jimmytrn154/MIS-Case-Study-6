"""Live evaluation of try-on region control on the repo owner's own photo (bug P1, E-30).

    python -m backend.eval_tryon --photo /path/outside/repo/me.jpg --out /path/outside/repo/eval_out

Runs every try-on-ready SKU through the real pipeline (MediaPipe detector, image model, composite, checks), once
with the region also sent to the image API as a mask hint and once without it, and reports per category:
drift, boundary alignment, region changed, pass/fail, retries and cost. Writes a before/after contact sheet per
category plus an overall one, and report.json / report.md, all in --out.

Privacy and cost rules:
  - --photo and --out must both be OUTSIDE the repo (nothing here may ever be committed)
  - the photo is read once into memory; only the outputs listed above are written, and only to --out
  - hard budget stop (default $5.00): a run starts only if spend so far + the worst case for that run
    (all attempts at the pre-call estimate) stays within it
  - the audit DB gets the usual try-on events (numbers only, never image data)
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from backend import adapter, audit, config, tryon
from backend import constants as C
from backend import tryon_regions as R

ALL_CONSENTS = {k: True for k in C.TRYON_CONSENTS}
THUMB_H = 360


def _outside_repo(p: Path) -> bool:
    return not config.inside_repo(p)          # case-insensitive, symlink- and ~-aware (config.inside_repo)


def targets() -> list[tuple[str, str | None, str]]:
    cat = adapter.get_catalog()
    out = []
    for sku in C.TRYON_ALLOWED_SKUS:
        colours = tryon.available_colours(sku)
        if colours:
            out.append((sku, colours[0], cat[sku]["identity"]["category"]))
    return out


def _thumb(im: Image.Image) -> Image.Image:
    s = THUMB_H / im.height
    return im.convert("RGB").resize((max(1, round(im.width * s)), THUMB_H), Image.LANCZOS)


def _overlay(canvas: Image.Image, alpha: np.ndarray, protected=None, old_item=None) -> Image.Image:
    """Pink = taken from the model (alpha), blue = protected (never edited), yellow outline = old item (E-34)."""
    base = np.asarray(canvas.convert("RGB"), dtype=np.float32)
    a = (alpha.astype(np.float32) / 255.0)[..., None] * 0.55
    out = base * (1 - a) + np.array([255, 60, 140], dtype=np.float32) * a
    if protected is not None:
        out[protected] = out[protected] * 0.55 + np.array([40, 110, 255], dtype=np.float32) * 0.45
    if old_item is not None and old_item.any():
        edge = old_item & ~(np.roll(old_item, 2, 0) & np.roll(old_item, -2, 0) & np.roll(old_item, 2, 1)
                            & np.roll(old_item, -2, 1))
        out[edge] = (255, 220, 0)
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGB")


def _label(text_lines: list[str], width: int) -> Image.Image:
    f = ImageFont.load_default(size=15)
    im = Image.new("RGB", (width, 20 * len(text_lines) + 8), (250, 250, 250))
    d = ImageDraw.Draw(im)
    for i, t in enumerate(text_lines):
        d.text((6, 4 + 20 * i), t, font=f, fill=(20, 20, 20))
    return im


def _row(cells: list[tuple[Image.Image, str]], caption: list[str]) -> Image.Image:
    thumbs = [_thumb(im) for im, _ in cells]
    heads = [_label([h], t.width) for (_, h), t in zip(cells, thumbs)]
    w = sum(t.width for t in thumbs) + 8 * (len(thumbs) + 1)
    lab = _label(caption, w)
    h = heads[0].height + THUMB_H + lab.height + 16
    row = Image.new("RGB", (w, h), (255, 255, 255))
    x = 8
    for t, hd in zip(thumbs, heads):
        row.paste(hd, (x, 4))
        row.paste(t, (x, 4 + hd.height))
        x += t.width + 8
    row.paste(lab, (0, 8 + heads[0].height + THUMB_H))
    return row


def _sheet(rows: list[Image.Image], title: str) -> Image.Image:
    head = _label([title], max(r.width for r in rows))
    w = max(r.width for r in rows)
    sheet = Image.new("RGB", (w, head.height + sum(r.height + 6 for r in rows)), (230, 230, 230))
    sheet.paste(head, (0, 0))
    y = head.height
    for r in rows:
        sheet.paste(r, (0, y))
        y += r.height + 6
    return sheet


def run_eval(client, photo: bytes, out_dir: Path, budget: float, quality: str, variants: list[bool],
             skus: list[str] | None = None, locator=None) -> dict:
    own = locator is None
    loc = locator or R.MediaPipeLocator()
    spent = 0.0
    results, rows_by_cat = [], {}
    worst = C.TRYON_COST_ESTIMATE_USD[quality] * C.TRYON_MAX_ATTEMPTS
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    stopped = None
    for sku, colour, category in targets():
        if skus and sku not in skus:
            continue
        for send_mask in variants:
            if spent + worst > budget:
                stopped = f"budget stop before {sku} mask={send_mask}: ${spent:.4f} spent + ${worst:.2f} worst case > ${budget:.2f}"
                print("  " + stopped)
                break
            seen: list[dict] = []
            t0 = time.perf_counter()
            res = tryon.run(client, photo=photo, sku_id=sku, color_code=colour, consents=ALL_CONSENTS,
                            session_id=f"eval-{stamp}-{sku}-{'mask' if send_mask else 'nomask'}", quality=quality,
                            locator=loc, send_mask=send_mask, debug=seen.append)
            spent += res["cost_usd"]
            att = res["checks"]["per_attempt"]
            last = att[-1] if att else {}
            rec = {"sku_id": sku, "color_code": colour, "category": category,
                   "region": (res.get("region") or {}).get("kind"), "mask_hint": send_mask, "ok": res["ok"],
                   "refused": res["refused"], "attempts": len(att), "retries": max(0, len(att) - 1),
                   "drift": last.get("drift"), "ssim_outside": last.get("ssim_outside"),
                   "alignment": last.get("alignment"), "region_changed": last.get("region_changed"),
                   "ghost_width_px": last.get("ghost_width_px"), "leftover": last.get("leftover"),
                   "pose_shift": last.get("pose_shift"), "pose_point": last.get("pose_point"),
                   "body_parts": (res.get("region") or {}).get("body_parts"),
                   "edit_area_pct": last.get("edit_area_pct"), "per_attempt": att, "cost_usd": res["cost_usd"],
                   "seconds": round(time.perf_counter() - t0, 1), "turn_id": res["turn_id"]}
            results.append(rec)
            status = "PASS" if res["ok"] else f"FAIL ({res['refused']['reason']})"
            print(f"  {category:9} {sku} mask={'on ' if send_mask else 'off'} {status:24} attempts={len(att)} "
                  f"drift={rec['drift']} align={rec['alignment']} changed={rec['region_changed']} ghost={rec['ghost_width_px']}px "
                  f"leftover={rec['leftover']} pose={rec['pose_shift']}@{rec['pose_point']} "
                  f"${res['cost_usd']:.4f} (total ${spent:.4f})")
            # contact-sheet row: photo | region | raw model output | final preview (watermarked)
            if seen:
                d = seen[-1]
                x0, y0, x1, y1 = d["box"]
                crop = lambda im: im.crop((x0, y0, x1, y1))     # noqa: E731
                final = (Image.open(io.BytesIO(base64.b64decode(res["image"].split(",", 1)[1]))) if res["ok"]
                         else Image.new("RGB", (x1 - x0, y1 - y0), (200, 200, 200)))
                if res["ok"]:                                          # full-size preview for the eye check
                    final.save(out_dir / f"final_{category}_{sku}_{'mask' if send_mask else 'nomask'}.png")
                cells = [(crop(d["canvas"]), "your photo"), (crop(_overlay(d["canvas"], d["alpha"], d.get("protected"), d.get("old_item"))),
                          "model (pink) · protected (blue) · old item (yellow)"),
                         (crop(d["generated"]), "raw model output"),
                         (final, "final preview" if res["ok"] else "refused")]
                cap = [f"{sku} {category} · mask hint {'on' if send_mask else 'off'} · {status} · attempts {len(att)}",
                       f"drift {rec['drift']} · alignment {rec['alignment']} · region changed {rec['region_changed']}"
                       f" · mixed edge {rec['ghost_width_px']} px · leftover {rec['leftover']}"
                       f" · pose shift {rec['pose_shift']} ({rec['pose_point']})"
                       f" · ${res['cost_usd']:.4f}"]
                rows_by_cat.setdefault(category, []).append(_row(cells, cap))
            elif res["refused"]:
                rows_by_cat.setdefault(category, []).append(
                    _row([(Image.new("RGB", (240, 360), (200, 200, 200)), "no image")],
                         [f"{sku} {category} · mask {'on' if send_mask else 'off'} · {status}",
                          res["refused"]["message"][:110]]))
        if stopped:
            break
    if own:
        loc.close()
    sheets = {}
    for cat_name, rows in rows_by_cat.items():
        p = out_dir / f"contact_{cat_name}.png"
        _sheet(rows, f"Try-on region control · {cat_name} · {quality} · {stamp}").save(p)
        sheets[cat_name] = str(p)
    all_rows = [r for rows in rows_by_cat.values() for r in rows]
    if all_rows:
        p = out_dir / "contact_all.png"
        _sheet(all_rows, f"Try-on region control · all categories · {quality} · {stamp}").save(p)
        sheets["all"] = str(p)
    summary = summarise(results)
    report = {"at": stamp, "quality": quality, "model": getattr(client, "model", None), "budget_usd": budget,
              "spent_usd": round(spent, 6), "stopped": stopped, "prompt_version": tryon.prompt_version(),
              "thresholds": {"alignment_min": C.TRYON_ALIGNMENT_MIN, "region_changed_min": C.TRYON_REGION_CHANGED_MIN,
                             "ghost_max_width_px": C.TRYON_GHOST_MAX_WIDTH_PX,
                             "change_pixel_delta": C.TRYON_CHANGE_PIXEL_DELTA},
              "summary": summary, "results": results, "contact_sheets": sheets}
    (out_dir / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (out_dir / "report.md").write_text(render_md(report), encoding="utf-8")
    return report


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 4) if xs else None


def summarise(results: list[dict]) -> dict:
    out: dict = {}
    for r in results:
        key = f"{r['category']}|{'mask' if r['mask_hint'] else 'nomask'}"
        out.setdefault(key, []).append(r)
    summ = {}
    for key, rs in sorted(out.items()):
        summ[key] = {"runs": len(rs), "passed": sum(r["ok"] for r in rs), "retries": sum(r["retries"] for r in rs),
                     "drift": _mean([r["drift"] for r in rs]), "alignment": _mean([r["alignment"] for r in rs]),
                     "ghost_width_px": _mean([r["ghost_width_px"] for r in rs]),
                     "leftover": _mean([r["leftover"] for r in rs]), "pose_shift": _mean([r["pose_shift"] for r in rs]),
                     "region_changed": _mean([r["region_changed"] for r in rs]),
                     "cost_usd": round(sum(r["cost_usd"] for r in rs), 6)}
    return summ


def render_md(rep: dict) -> str:
    L = [f"# Try-on region control: live evaluation ({rep['at']})", "",
         f"Model `{rep['model']}`, quality {rep['quality']}, prompt {rep['prompt_version']}. "
         f"Spent ${rep['spent_usd']:.4f} of the ${rep['budget_usd']:.2f} budget."
         + (f" Stopped: {rep['stopped']}." if rep["stopped"] else ""), "",
         "| Category | Mask hint | Runs | Passed | Retries | Drift | Alignment | Region changed | Mixed edge px | Leftover"
         " | Pose shift | Cost |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for key, s in rep["summary"].items():
        cat, m = key.split("|")
        L.append(f"| {cat} | {'on' if m == 'mask' else 'off'} | {s['runs']} | {s['passed']} | {s['retries']} | "
                 f"{s['drift']} | {s['alignment']} | {s['region_changed']} | {s['ghost_width_px']} | {s['leftover']} | "
                 f"{s['pose_shift']} | ${s['cost_usd']:.4f} |")
    L += ["", "| SKU | Category | Mask | Result | Attempts | Drift | Alignment | Region changed | Cost |",
          "|---|---|---|---|---|---|---|---|---|"]
    for r in rep["results"]:
        res = "pass" if r["ok"] else f"refused: {r['refused']['reason']}"
        L.append(f"| {r['sku_id']} | {r['category']} | {'on' if r['mask_hint'] else 'off'} | {res} | {r['attempts']} | "
                 f"{r['drift']} | {r['alignment']} | {r['region_changed']} | ${r['cost_usd']:.4f} |")
    L.append("")
    return "\n".join(L)


def main() -> int:
    from backend.llm import OpenAIImageClient
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--photo", type=Path, required=True, help="your own photo (must be outside the repo)")
    ap.add_argument("--out", type=Path, required=True, help="output folder (must be outside the repo)")
    ap.add_argument("--budget", type=float, default=5.00, help="hard stop in USD (default 5.00)")
    ap.add_argument("--quality", default=C.TRYON_QUALITY_RECORDING, choices=C.TRYON_QUALITIES)
    ap.add_argument("--mask", choices=["both", "on", "off"], default="both")
    ap.add_argument("--sku", action="append", dest="skus")
    a = ap.parse_args()
    a.photo, a.out = a.photo.expanduser(), a.out.expanduser()
    if not _outside_repo(a.photo):
        raise SystemExit("--photo must be outside the repo (it must never be committed)")
    if not _outside_repo(a.out):
        raise SystemExit("--out must be outside the repo (outputs must never be committed)")
    if a.budget > 5.00:
        raise SystemExit("--budget is capped at $5.00 (repo owner decision 2026-11-29)")
    audit.ensure_configured()
    a.out.mkdir(parents=True, exist_ok=True)
    photo = a.photo.read_bytes()
    variants = {"both": [True, False], "on": [True], "off": [False]}[a.mask]
    print(f"evaluating {len(targets())} products x {len(variants)} variant(s), quality {a.quality}, "
          f"budget ${a.budget:.2f}")
    rep = run_eval(OpenAIImageClient(), photo, a.out, a.budget, a.quality, variants, a.skus)
    del photo
    print(render_md(rep))
    print("contact sheets:", json.dumps(rep["contact_sheets"], indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
