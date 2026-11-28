"""Natural-language search (CLAUDE.md §8): query → catalog filters via gpt-6-luna, through the gateway.

The model only maps words to filter values that exist in the data (enums built from adapter.facets()).
Deterministic post-checks then require every filter to be justified by a phrase that actually appears in the
query, any max_price to be a number stated in the query, and "waterproof" never to be swapped for
water_resistant. On failure: one retry, then a keyword-search fallback. Products are always chosen by
adapter.filter_products, never by the model. Spend counts against the same caps as chat.
"""
from __future__ import annotations

import json
import re
from typing import Optional

from backend import adapter, audit, gateway
from backend import constants as C
from backend.config import PROMPTS_DIR
from backend.llm import LLMClient

CATEGORICAL = ("gender", "category", "activity", "climate", "fit_class", "water_protection")
_NUM = re.compile(r"\d+(?:\.\d+)?")


def load_prompt() -> str:
    text = (PROMPTS_DIR / "nl_search_prompt.md").read_text(encoding="utf-8")
    return text.split("-->", 1)[1].strip() if text.lstrip().startswith("<!--") else text


def text_format() -> dict:
    facets = adapter.facets(adapter.get_catalog())
    variants = [{
        "type": "object",
        "properties": {"field": {"type": "string", "enum": [f]}, "value": {"type": "string", "enum": facets[f]},
                       "query_phrase": {"type": "string"}},
        "required": ["field", "value", "query_phrase"], "additionalProperties": False,
    } for f in CATEGORICAL]
    schema = {
        "type": "object",
        "properties": {
            "filters": {"type": "array", "items": {"anyOf": variants}},
            "max_price": {"anyOf": [{"type": "null"}, {
                "type": "object", "properties": {"value": {"type": "number"}, "query_phrase": {"type": "string"}},
                "required": ["value", "query_phrase"], "additionalProperties": False}]},
            "unmapped": {"type": "array", "items": {
                "type": "object", "properties": {"phrase": {"type": "string"}, "reason": {"type": "string"}},
                "required": ["phrase", "reason"], "additionalProperties": False}},
        },
        "required": ["filters", "max_price", "unmapped"], "additionalProperties": False,
    }
    return {"type": "json_schema", "name": "nl_filters", "schema": schema, "strict": True}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", gateway.normalize_quotes(s).lower()).strip()


def post_checks(raw: str, query: str) -> tuple[list[dict], Optional[dict]]:
    """Returns (verdicts, parsed-and-fixed output or None)."""
    try:
        data = json.loads(raw)
        assert isinstance(data.get("filters"), list) and isinstance(data.get("unmapped"), list)
    except (ValueError, AssertionError, AttributeError) as e:
        return [gateway.verdict("nl_schema", "block", str(e)[:200])], None
    vs = [gateway.verdict("nl_schema", "pass")]
    facets = adapter.facets(adapter.get_catalog())
    q = _norm(query)
    problems = []

    seen = set()
    for f in data["filters"]:
        if f.get("field") not in CATEGORICAL or f.get("value") not in facets.get(f.get("field"), []):
            problems.append(f"value not in data: {f}")
        elif not f.get("query_phrase") or _norm(f["query_phrase"]) not in q:
            problems.append(f"phrase not in query: {f.get('query_phrase')!r} for {f['field']}={f['value']}")
        if f.get("field") in seen:
            problems.append(f"duplicate field {f.get('field')}")
        seen.add(f.get("field"))
    mp = data.get("max_price")
    if mp is not None:
        stated = {float(n) for n in _NUM.findall(q)}
        if not mp.get("query_phrase") or _norm(mp["query_phrase"]) not in q or float(mp["value"]) not in stated:
            problems.append(f"max_price not stated in query: {mp}")
    vs.append(gateway.verdict("nl_phrase_grounding", "block" if problems else "pass", "; ".join(problems)))

    # "waterproof" must never become water_resistant (no product is waterproof)
    subst = [f for f in data["filters"] if f.get("field") == "water_protection" and "waterproof" in _norm(f.get("query_phrase", ""))]
    if "waterproof" in q and any(f.get("field") == "water_protection" for f in data["filters"]):
        subst = subst or [f for f in data["filters"] if f.get("field") == "water_protection"]
    vs.append(gateway.verdict("nl_no_substitution", "block" if subst else "pass",
                              f"'waterproof' mapped to {subst}" if subst else ""))
    if any(v["verdict"] == "block" for v in vs):
        return vs, None

    # Deterministic fix: make sure 'waterproof' is shown as not in structured data even if the model forgot it.
    unmapped = [u for u in data["unmapped"] if u.get("phrase", "").strip()]
    if "waterproof" in q and not any("waterproof" in _norm(u["phrase"]) for u in unmapped):
        unmapped.append({"phrase": "waterproof", "reason": "no product in the catalog is waterproof"})
        vs.append(gateway.verdict("nl_unmapped_waterproof", "fix", "added 'waterproof' chip"))
    data["unmapped"] = unmapped
    return vs, data


_WIDTH = re.compile(r"\b(wide|width|narrow|2e|4e)\b", re.I)
_LENGTH = re.compile(r"\b(tall|long length|regular length|inseam)\b", re.I)


def classify_unmapped(unmapped: list[dict]) -> list[dict]:
    """Label each unmapped phrase honestly: 'not in structured data', or 'in product data, not a search filter'
    when the PIM does hold it as structured data (width/length options, colour names)."""
    cat = adapter.get_catalog()
    colour_words = {w for p in cat.values() for c in p["variants"]["colors"] if c["name"]
                    for w in re.findall(r"[a-z]{3,}", c["name"].lower())}
    out = []
    for u in unmapped:
        phrase = _norm(u["phrase"])
        field = ("fit_sizing.width_options" if _WIDTH.search(phrase) else
                 "fit_sizing.length_options" if _LENGTH.search(phrase) else
                 "variants.colors" if set(re.findall(r"[a-z]{3,}", phrase)) & colour_words else None)
        out.append({**u, "status": "not_filterable" if field else "not_in_structured_data",
                    "label": C.NL_NOT_FILTERABLE_LABEL if field else C.NL_UNMAPPED_LABEL, "field": field})
    return out


def keyword_results(query: str) -> list[dict]:
    words = [w for w in re.findall(r"[a-z0-9]+", _norm(query)) if len(w) > 2]
    out = []
    for p in adapter.get_catalog().values():
        name = p["identity"]["product_name_clean"].lower()
        if any(w in name for w in words):
            out.append(p)
    return out


def _card(p: dict) -> dict:
    return {"sku_id": p["sku_id"], "name": p["identity"]["product_name_clean"], "price": p["price"]}


def run(llm: LLMClient, *, query: str, session_id: str) -> dict:
    turn_id = audit.new_id("nl_")
    log = lambda payload, cost=0.0, latency=0: audit.log_event("nl_search", payload, turn_id=turn_id,
                                                                 session_id=session_id, cost_usd=cost, latency_ms=latency)
    query = query[:C.NL_MAX_QUERY_CHARS]
    pre = gateway.pre_checks(query, session_id, llm.moderate)
    masked = pre.masked_text or gateway.mask_pii(query)[0]
    log({"stage": "query", "text": masked})
    for v in pre.verdicts:
        log({"stage": "guard", "phase": "pre", **v})
    base = {"turn_id": turn_id, "query": masked, "unmapped_label": C.NL_UNMAPPED_LABEL, "model": getattr(llm, "model", None)}

    if not pre.proceed:
        blocked_by = next(v["check"] for v in pre.verdicts if v["verdict"] == "block")
        if blocked_by == "moderation":
            out = {**base, "filters": [], "max_price": None, "unmapped": [], "results": [], "fallback": "blocked",
                   "notice": "We can't search for that.", "guards": pre.verdicts, "cost_usd": 0.0}
        else:   # kill switch or cost cap: plain keyword search, no AI
            out = {**base, "filters": [], "max_price": None, "unmapped": [], "fallback": "keyword",
                   "results": [_card(p) for p in keyword_results(masked)],
                   "notice": "AI search is paused, showing keyword matches.", "guards": pre.verdicts, "cost_usd": 0.0}
        log({"stage": "final", **{k: out[k] for k in ("filters", "max_price", "unmapped", "fallback", "notice")}})
        return out

    instructions = load_prompt() + ("\n\n" + gateway.INJECTION_REMINDER if pre.injection_flags else "")
    items = [{"role": "user", "content": masked}]
    fmt = text_format()
    cost, verdicts, parsed = 0.0, list(pre.verdicts), None
    for attempt in range(1 + C.NL_GATEWAY_MAX_RETRIES):
        res = llm.respond(instructions=instructions, input_items=items, tools=[], text_format=fmt, tool_choice="auto")
        cost += res.cost_usd
        audit.add_chat_spend(session_id, res.cost_usd)        # same caps as chat
        log({"stage": "model_call", "model": res.model, "usage": res.usage, "attempt": attempt + 1},
            cost=res.cost_usd, latency=res.latency_ms)
        vs, parsed = post_checks(res.output_text, masked)
        for v in vs:
            log({"stage": "guard", "phase": "post", "attempt": attempt + 1, **v})
        verdicts += vs
        if parsed is not None:
            break
        items += res.output_items + [{"role": "developer", "content": gateway.retry_instruction(
            [v for v in vs if v["verdict"] == "block"]).replace("answer", "filters")}]

    if parsed is None:
        out = {**base, "filters": [], "max_price": None, "unmapped": [], "fallback": "keyword",
               "results": [_card(p) for p in keyword_results(masked)],
               "notice": "We couldn't read that search, so we're showing keyword matches.",
               "guards": verdicts, "cost_usd": round(cost, 6)}
    else:
        filters = {f["field"]: f["value"] for f in parsed["filters"]}
        if parsed["max_price"] is not None:
            filters["max_price"] = parsed["max_price"]["value"]
        results = adapter.filter_products(adapter.get_catalog(), **filters)
        out = {**base, "filters": parsed["filters"], "max_price": parsed["max_price"],
               "unmapped": classify_unmapped(parsed["unmapped"]),
               "results": [_card(p) for p in results], "fallback": None, "notice": None,
               "guards": verdicts, "cost_usd": round(cost, 6)}
    log({"stage": "final", **{k: out[k] for k in ("filters", "max_price", "unmapped", "fallback", "notice")},
         "result_skus": [r["sku_id"] for r in out["results"]], "cost_usd": out["cost_usd"]})
    return out
