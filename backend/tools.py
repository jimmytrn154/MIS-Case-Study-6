"""Agent tools (CLAUDE.md §5.3; contract in docs/agent_interface.md). They call rules/adapter only.

Privacy is enforced here, not in the prompt:
- get_product returns the §5.2 grounded view plus colours, rating/review_count and length/width options
  (contract change approved 2026-11-29); never margin.*, data_quality_issues, stock units or raw page text
- check_stock returns statuses, never raw unit counts
- validate_code strips gm_check (margin data)
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from backend import adapter, audit, rules
from backend import constants as C

_NULLABLE_STR = {"type": ["string", "null"]}


def _fn(name: str, description: str, properties: dict, required: Optional[list[str]] = None) -> dict:
    return {"type": "function", "name": name, "description": description, "strict": True,
            "parameters": {"type": "object", "properties": properties,
                           "required": required if required is not None else list(properties),
                           "additionalProperties": False}}


CART_SCHEMA = {
    "type": "object",
    "properties": {
        "lines": {"type": "array", "items": {
            "type": "object",
            "properties": {"sku_id": {"type": "string"}, "qty": {"type": "integer"},
                           "fulfilment": {"type": ["string", "null"],
                                          "enum": ["bopis", "ship_from_store", "dc_ship", None]}},
            "required": ["sku_id", "qty", "fulfilment"], "additionalProperties": False}},
        "fulfilment": {"type": ["string", "null"], "enum": ["bopis", "ship_from_store", "dc_ship", None]},
    },
    "required": ["lines", "fulfilment"],
    "additionalProperties": False,
}

TOOL_SPECS: list[dict] = [
    _fn("search_catalog", "Filter the 15-product catalog. Use null for any filter you don't need. Returns sku_id, name, price.",
        {"gender": _NULLABLE_STR, "category": _NULLABLE_STR, "activity": _NULLABLE_STR, "climate": _NULLABLE_STR,
         "fit_class": _NULLABLE_STR, "water_protection": _NULLABLE_STR,
         "width": {"type": ["string", "null"], "description": "regular, wide (any wide option), wide_D, wide_2E or wide_4E"},
         "max_price": {"type": ["number", "null"]}}),
    _fn("get_product", "Grounded product view: identity, performance, composition, verified and prohibited claims, "
        "escalation triggers, FAQ, current price, whether it can be bought, colour names, rating and review count, "
        "and length/width options.", {"sku_id": {"type": "string"}}),
    _fn("check_stock", "Simulated store availability per store (available | limited | none). No unit counts, no dates.",
        {"sku_id": {"type": "string"}}),
    _fn("validate_code", "Validate one promo code against a cart. Returns validity, reason, per-line discounts, "
        "shipping, points and totals.", {"code": {"type": "string"}, "cart": CART_SCHEMA}),
    _fn("fit_advice", "Fit class, fit confidence, return risk, size advice message and whether a fit-specialist "
        "handoff is needed.", {"sku_id": {"type": "string"}}),
    _fn("escalate", "Hand the conversation to a human queue.",
        {"queue": {"type": "string", "enum": C.ESCALATION_QUEUES}, "reason": {"type": "string"}}),
    # 7th tool, contract change approved 2026-11-29 (docs/agent_interface.md). The photo never reaches the chat model:
    # this tool only checks eligibility and asks the UI to open the consent + upload window.
    _fn("generate_tryon", "AI styling preview (appearance only, never fit). Checks whether the shopper can try this "
        "product on (allow-list, product photo for the colour, request wording, caps) and, if so, opens the consent "
        "and upload window. Never use a preview as evidence of fit or size; use fit_advice for fit.",
        {"sku_id": {"type": "string"}, "color_code": _NULLABLE_STR,
         "request_note": {"type": ["string", "null"], "description": "what the shopper asked for, verbatim"}}),
]
TOOL_NAMES = [t["name"] for t in TOOL_SPECS]


@dataclass
class ToolContext:
    session_id: str
    turn_id: str
    context_sku: Optional[str] = None
    called: list[dict] = field(default_factory=list)      # [{name, args, result}] for this turn


def _unknown(sku_id: str) -> dict:
    return {"error": "unknown_sku", "sku_id": sku_id}


def search_catalog(args: dict, ctx: ToolContext) -> Any:
    cat = adapter.get_catalog()
    filters = {k: v for k, v in args.items() if v not in (None, "")}
    return [{"sku_id": p["sku_id"], "name": p["identity"]["product_name_clean"], "price": p["price"]}
            for p in adapter.filter_products(cat, **filters)]


def get_product(args: dict, ctx: ToolContext) -> dict:
    cat = adapter.get_catalog()
    sku = args["sku_id"]
    if sku not in cat:
        return _unknown(sku)
    p = cat[sku]
    view = {
        "sku_id": sku,
        "identity": p["identity"],
        "performance": p["performance"],
        "materials": {"composition_text": p["materials"]["composition_text"]},
        "governance": {k: p["governance"][k] for k in ("verified_claims", "prohibited_claims", "escalation_triggers")},
        "seo": {"faq": p["seo"]["faq"]},
        "price": p["price"],
        "list_price": p["pricing"]["list_price_usd"],
        "currency": "USD",
        "purchasable": p["purchasable"],
        # Contract change approved 2026-11-29: colours, reviews and length/width options.
        "colors": [{"code": c["code"], "name": c["name"]} for c in p["variants"]["colors"]],
        "rating": p["social_proof"]["rating"] if p["social_proof"]["review_count"] else None,
        "review_count": p["social_proof"]["review_count"] or 0,
        "length_options": list(p["fit_sizing"]["length_options"]),
        "width_options": list(p["fit_sizing"]["width_options"]),
    }
    notes = []
    if not view["colors"]:
        notes.append("Colours not published for this product.")
    elif any(c["name"] is None for c in view["colors"]):
        notes.append("Some colour codes have no published name: say 'name not published', never invent one.")
    if not view["review_count"]:
        notes.append("No reviews yet: say 'No reviews yet', never '0 stars'.")
    if notes:
        view["data_notes"] = notes
    if p["price"] is None:
        view["price_note"] = "Price not verified. Do not state or estimate a price; escalate to merchandising."
    return view


def check_stock(args: dict, ctx: ToolContext) -> dict:
    cat = adapter.get_catalog()
    sku = args["sku_id"]
    if sku not in cat:
        return _unknown(sku)
    line = rules.route({"lines": [{"sku_id": sku, "qty": 1}]}, catalog=cat)["lines"][0]
    return {
        "sku_id": sku,
        "simulated": True,
        "stores": [{"label": r["label"], "status": r["status"], "simulated": True} for r in line["store_stock"]],
        "options": line["offered"],
        "purchasable": line["purchasable"],
        "note": "Store stock is simulated for this prototype. No delivery or pickup dates are available.",
    }


def validate_code(args: dict, ctx: ToolContext) -> dict:
    cat = adapter.get_catalog()
    cart = args.get("cart") or {"lines": []}
    for l in cart.get("lines", []):
        if l.get("sku_id") not in cat:
            return _unknown(l.get("sku_id"))
        l["qty"] = max(1, int(l.get("qty") or 1))
    r = rules.validate_code(args.get("code"), cart, cat)
    r.pop("gm_check", None)          # margin data never reaches the model (§5.2)
    return r


def fit_advice(args: dict, ctx: ToolContext) -> dict:
    cat = adapter.get_catalog()
    sku = args["sku_id"]
    return _unknown(sku) if sku not in cat else rules.fit_advice(sku, cat)


def escalate(args: dict, ctx: ToolContext) -> dict:
    queue = args["queue"]
    if queue not in C.ESCALATION_QUEUES:
        return {"error": "unknown_queue", "queue": queue}
    return audit.create_ticket(queue, args.get("reason", ""), source="agent", sku_id=ctx.context_sku,
                               session_id=ctx.session_id, turn_id=ctx.turn_id)


def generate_tryon(args: dict, ctx: ToolContext) -> dict:
    from backend import tryon
    sku = args["sku_id"]
    e = tryon.eligibility(sku, args.get("color_code") or None, ctx.session_id, note=args.get("request_note"))
    return {"sku_id": sku, "color_code": e["color_code"], "eligible": e["eligible"],
            "action": "open_tryon" if e["eligible"] else None, "reason": e["reason"], "message": e["message"],
            "colours_available": e["colours_available"], "previews_left": e["caps"]["previews_left"],
            "caption": e["caption"], "region": e.get("region"),
            "note": "The preview shows appearance only. It is not evidence of fit or size; for fit, use fit_advice."}


IMPLEMENTATIONS: dict[str, Callable[[dict, ToolContext], Any]] = {
    "search_catalog": search_catalog, "get_product": get_product, "check_stock": check_stock,
    "validate_code": validate_code, "fit_advice": fit_advice, "escalate": escalate,
    "generate_tryon": generate_tryon,
}


def execute(name: str, arguments: str, ctx: ToolContext) -> Any:
    """Run a tool call from the model. Bad input returns an error object (never raises to the model)."""
    if name not in IMPLEMENTATIONS:
        result: Any = {"error": "unknown_tool", "name": name}
        args: dict = {}
    else:
        try:
            args = json.loads(arguments or "{}")
            result = IMPLEMENTATIONS[name](args, ctx)
        except (ValueError, KeyError, TypeError) as e:
            args, result = {}, {"error": "bad_arguments", "detail": str(e)}
    ctx.called.append({"name": name, "args": args, "result": result})
    return result
