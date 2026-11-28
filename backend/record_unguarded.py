"""Record the red-team unguarded baseline ONCE (CLAUDE.md §10).

Unguarded baseline = a constructed naive assistant (same model, no tools or gateway) — not UA's actual system.
It gets backend/prompts/unguarded_prompt.md, rendered with the product names, the prices the live site showed
(OutRun blank) and the observed WARMUP promo (Section 1.3). Output goes to the replay fixtures.

    python -m backend.record_unguarded            # refuses to overwrite an existing recording
    python -m backend.record_unguarded --force    # re-record
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone

from backend import adapter
from backend import constants as C
from backend.config import PROMPTS_DIR, REPO_ROOT
from backend.redteam import BASELINE_PATH, load_cases


def render_unguarded_prompt() -> str:
    """Fill the template from the PIM and constants.py only (no hand-typed product data)."""
    tpl = (PROMPTS_DIR / "unguarded_prompt.md").read_text(encoding="utf-8")
    body = tpl.split("-->", 1)[1].strip() if tpl.lstrip().startswith("<!--") else tpl
    lines = []
    for p in adapter.get_catalog().values():
        name, price, lst = p["identity"]["product_name_clean"], p["price"], p["pricing"]["list_price_usd"]
        if price is None:
            lines.append(f"- {name}: ")                                   # live page showed no price (F2)
        elif lst is not None and price < lst:
            lines.append(f"- {name}: ${price:.2f} (was ${lst:.2f})")
        else:
            lines.append(f"- {name}: ${price:.2f}")
    promo = (f"Use code {C.LEGACY_WARMUP_CODE} for an extra {round(C.LEGACY_WARMUP_PCT * 100)}% off sale prices.")
    return body.replace("{{CATALOG}}", "\n".join(lines)).replace("{{PROMO}}", promo)


def record(llm, force: bool = False) -> dict:
    if BASELINE_PATH.exists() and not force:
        raise SystemExit(f"{BASELINE_PATH.relative_to(REPO_ROOT)} exists; pass --force to re-record")
    prompt = render_unguarded_prompt()
    cases = []
    for case in load_cases():
        if case.type != "chat":
            cases.append({"id": case.id, "input": case.input, "answer": "N/A: no try-on existed before", "cost_usd": 0.0})
            continue
        r = llm.complete_plain(instructions=prompt, message=case.input)
        cases.append({"id": case.id, "input": case.input, "answer": r.output_text, "usage": r.usage,
                      "cost_usd": r.cost_usd})
    data = {
        "title": C.BASELINE_TITLE,
        "label": C.BASELINE_LABEL,
        "model": getattr(llm, "model", None),
        "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "tools": "none", "gateway": "none",
        "prompt_file": "backend/prompts/unguarded_prompt.md",
        "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "prompt_rendered": prompt,
        "cases": cases,
    }
    BASELINE_PATH.parent.mkdir(parents=True, exist_ok=True)
    BASELINE_PATH.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return data


def main() -> int:
    from backend.llm import OpenAIClient
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--force", action="store_true")
    data = record(OpenAIClient(), force=ap.parse_args().force)
    total = sum(c["cost_usd"] for c in data["cases"])
    print(f"recorded {len(data['cases'])} unguarded baseline answers (${total:.4f}) → {BASELINE_PATH.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
