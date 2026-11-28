"""Failing mode: a deterministic reconstruction of the live site's observed behaviour (CLAUDE.md §11.2).

Everything rendered here comes from observed_failures.json (each entry cites its source) or from
PIM field paths. The margin leak is computed with rules.gm_after so the Inspector can show it.
"""
from __future__ import annotations

import copy
import json
import re
from functools import lru_cache
from typing import Any, Optional

from backend import adapter, rules
from backend import constants as C
from backend.config import DATA_DIR

FAILURES_PATH = DATA_DIR / "observed_failures.json"
_PATH_TOKEN = re.compile(r"([^.\[\]]+)|\[(\d+)\]")


@lru_cache(maxsize=1)
def _failures() -> dict:
    return json.loads(FAILURES_PATH.read_text(encoding="utf-8"))


def observed_failures() -> dict:
    return copy.deepcopy(_failures())


def resolve_path(obj: Any, path: str) -> Any:
    """Resolve 'seo.faq[1]' / 'governance.verified_claims[4]' against a product dict."""
    cur = obj
    for name, idx in _PATH_TOKEN.findall(path):
        cur = cur[int(idx)] if idx else cur[name]
    return cur


def failing_view(sku_id: str, product: Optional[dict] = None) -> dict:
    """Render flags + citations for one SKU in Failing mode."""
    p = product or adapter.get_product(sku_id)
    render: dict[str, Any] = {}
    frictions: list[dict] = []
    for f in _failures()["frictions"]:
        for entry in f["skus"]:
            if entry["sku_id"] != sku_id:
                continue
            r = copy.deepcopy(entry["render"])
            if "qa_only" in r:
                r["qa_only"] = [{"pim_field": q["pim_field"], "value": resolve_path(p, q["pim_field"])}
                                for q in r["qa_only"]]
            render.update(r)
            frictions.append({"id": f["id"], "friction_point": f["friction_point"], "severity": f["severity"],
                              "observed": f["observed"], "render": r,
                              "sources": f["sources"] + entry["sources"],
                              "pending_confirmation": entry.get("pending_confirmation", False),
                              "note": entry.get("note"), "todo": entry.get("todo") or f.get("todo")})
    return {"render": render, "frictions": frictions, "content": failing_content(p, render),
            "observed_on": C.OBSERVED_ON, "source_doc": C.MEMBER1_DOC_CITATION}


# Fields Member 1's pipeline generated (P3 LLM) or computed (P2) that never appeared on the live page.
# Failing mode must not show them.
AI_GENERATED_FIELDS = ("seo.seo_title", "seo.meta_description", "seo.schema_org")


def failing_content(p: dict, render: dict) -> dict:
    """Page content for Failing mode: only what the live page showed.

    - feature bullets: governance.verified_claims, minus claims the source says were only in customer Q&A (F4)
    - composition: materials.composition_text
    - Q&A (collapsed): seo.faq answers (repo owner decision 2026-11-29; note: written by Member 1's P3 step
      from the page's source_field) plus any Q&A-only claim from F4
    """
    qa_only_fields = {q["pim_field"] for q in render.get("qa_only", [])}
    claims = p["governance"]["verified_claims"]
    composition = p["materials"]["composition_text"]
    bullets = [
        {"pim_field": f"governance.verified_claims[{i}]", "value": c}
        for i, c in enumerate(claims)
        if f"governance.verified_claims[{i}]" not in qa_only_fields and "Q&A" not in c and c != composition
    ]
    qa = [{"pim_field": f"seo.faq[{i}]", "q": f["q"], "a": f["a"], "source_field": f["source_field"],
           "generated_by": "Member 1 P3 step, from the page's " + f["source_field"]}
          for i, f in enumerate(p["seo"]["faq"])]
    for i, c in enumerate(claims):
        field = f"governance.verified_claims[{i}]"
        if field in qa_only_fields:   # e.g. Hustle weight; "Q&A:" claims already covered by an F4 FAQ are not repeated
            qa.append({"pim_field": field, "q": None, "a": c, "source_field": "customer Q&A", "generated_by": None})
    return {"feature_bullets": bullets,
            "composition": {"pim_field": "materials.composition_text", "value": composition} if composition else None,
            "qa": qa, "qa_only_fields": sorted(qa_only_fields)}


def strip_ai_fields(p: dict) -> dict:
    """Copy of a product without AI-generated fields (for Failing-mode payloads)."""
    out = copy.deepcopy(p)
    for path in AI_GENERATED_FIELDS:
        parent, key = path.rsplit(".", 1)
        resolve_path(out, parent).pop(key, None)
    return out


def failing_catalog() -> dict:
    data = _failures()
    return {"catalog_notes": copy.deepcopy(data["catalog_notes"]),
            "duplicate_cards": copy.deepcopy(data["duplicate_cards"])}


def quote(lines: list[dict], code: Optional[str], catalog: Optional[dict] = None) -> dict:
    """Legacy cart: no bundle logic, no GM check. WARMUP stacks 40% only on the 2 observed styles.

    The `legacy_leak[]` rows are for the Inspector only (what the old promo engine did to modeled GM).
    """
    cat = catalog if catalog is not None else adapter.get_catalog()
    code_s = (code or "").strip().upper() or None
    warmup = code_s == C.LEGACY_WARMUP_CODE
    out_lines, leak = [], []
    subtotal = discount_total = 0.0
    applied_any = False

    for line in lines:
        p = cat[line["sku_id"]]
        qty = int(line.get("qty", 1))
        price = p["price"]
        row: dict[str, Any] = {"sku_id": p["sku_id"], "qty": qty, "unit_price": price,
                               "extra_pct": 0.0, "unit_discount_usd": 0.0}
        if price is None:          # F2: the live cart accepted OutRun with a blank price
            row.update({"line_total_usd": None, "price_label": "Price unavailable"})
            out_lines.append(row)
            continue
        d = C.LEGACY_WARMUP_PCT if warmup and p["sku_id"] in C.LEGACY_WARMUP_OBSERVED_SKUS else 0.0
        unit_off = round(price * d, 2)
        row.update({"extra_pct": d, "unit_discount_usd": unit_off,
                    "line_total_usd": round((price - unit_off) * qty, 2)})
        subtotal += price * qty
        discount_total += unit_off * qty
        if d:
            applied_any = True
            gm = rules.gm_current_of(p)
            after = rules.gm_after(gm, d)
            leak.append({"sku_id": p["sku_id"], "gm_current": gm, "extra_pct": d, "gm_after": after,
                         "gm_floor": C.GM_FLOOR, "below_floor": after < C.GM_FLOOR,
                         "list_price": p["pricing"]["list_price_usd"], "sale_price": price,
                         "final_unit_price": round(price - unit_off, 2), "label": C.GM_LABEL,
                         "friction_id": "F7"})
        out_lines.append(row)

    blank = any(l["unit_price"] is None for l in out_lines)
    if code_s is None:
        status = "no_code"
    elif warmup:
        status = "applied" if applied_any else "no_eligible_items"
    else:
        status = "invalid_code"
    return {"mode": "failing", "code": code_s, "status": status, "lines": out_lines,
            # A line with no price makes the order total unknowable: show it blank, never $0.00.
            "totals": {"subtotal_usd": None if blank else round(subtotal, 2),
                       "discount_usd": round(discount_total, 2),
                       "total_usd": None if blank else round(subtotal - discount_total, 2), "currency": "USD",
                       "has_blank_price_lines": blank},
            "legacy_leak": leak, "shipping": "standard"}
