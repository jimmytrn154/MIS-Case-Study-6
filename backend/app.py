"""FastAPI app. Run from repo root: uvicorn backend.app:app --reload"""
from __future__ import annotations

import json
from contextlib import asynccontextmanager
from typing import Literal, Optional, Union

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from backend import adapter, agent, audit, config, gateway, legacy, rules, tryon, validate_images
from backend import constants as C
from backend.llm import ImageClient, LLMClient, OpenAIClient, OpenAIImageClient

DISCLAIMER = "Academic prototype — not affiliated with Under Armour. Store stock is simulated."

Mode = Literal["failing", "turnaround"]


@asynccontextmanager
async def lifespan(_app: FastAPI):
    adapter.get_catalog()   # fails fast if a §3.3 invariant is broken
    legacy.observed_failures()
    audit.ensure_configured()
    agent.load_prompt(force=True)
    tryon.get_locator()     # load the local pose model once (never inside a request); missing model = try-on off
    yield
    tryon.close_locator()


app = FastAPI(title="UA Turnaround Storefront Prototype (academic)", version="0.2.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Product images (team-supplied, git-ignored) are served through a route, not a static mount, so EXIF/XMP/ICC
# metadata is stripped and only files listed in a valid manifest entry are reachable (decision 2026-11-29).


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------
class Line(BaseModel):
    sku_id: str
    qty: int = Field(1, ge=1, le=20)
    fulfilment: Optional[Literal["bopis", "ship_from_store", "dc_ship", "notify_me"]] = None


class QuoteRequest(BaseModel):
    lines: list[Line]
    code: Optional[Union[str, list[str]]] = None
    fulfilment: Optional[str] = None
    mode: Mode = "turnaround"


class RouteRequest(BaseModel):
    lines: list[Line]
    preferred: Optional[Union[str, dict[str, str]]] = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _known(sku_id: str, catalog: dict) -> None:
    if sku_id not in catalog:
        raise HTTPException(404, f"unknown sku_id {sku_id}")


def _hidden_colour_counts() -> dict[str, dict]:
    out = {}
    for f in legacy.observed_failures()["frictions"]:
        for e in f["skus"]:
            if "hidden_colour_count" in e["render"]:
                out[e["sku_id"]] = {"count": e["render"]["hidden_colour_count"], "sources": e["sources"]}
    return out


def _product_payload(p: dict, mode: Mode, catalog: dict) -> dict:
    if mode == "failing":
        out = legacy.strip_ai_fields(p)      # never ship AI-generated SEO copy to Failing mode
        out["failing"] = legacy.failing_view(p["sku_id"], p)
        return out
    out = dict(p)
    md = rules.max_discount(p["sku_id"], catalog)
    out["offer"] = {"tier": md["tier"], "status": md["status"], "bundle10_max_pct": md["max_discount_pct"],
                    "rule": "rules.max_discount", "label": C.PROMO_LABEL}
    out["colours_not_published"] = _hidden_colour_counts().get(p["sku_id"])
    return out


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@app.get("/api/health")
def health() -> dict:
    catalog = adapter.get_catalog()
    return {
        "status": "ok",
        "catalog": {
            "products": len(catalog),
            "purchasable": sum(p["purchasable"] for p in catalog.values()),
            "invariants": "passed",
        },
        "disclaimer": DISCLAIMER,
        "openai_key_configured": config.openai_key_present(),
        "models_configured": {
            "chat": bool(config.OPENAI_CHAT_MODEL),
            "image": bool(config.OPENAI_IMAGE_MODEL),
            "moderation": bool(config.OPENAI_MODERATION_MODEL),
        },
    }


@app.get("/api/products")
def list_products(
    mode: Mode = "turnaround",
    q: Optional[str] = None,
    gender: Optional[str] = None,
    category: Optional[str] = None,
    activity: Optional[str] = None,
    climate: Optional[str] = None,
    fit_class: Optional[str] = None,
    water_protection: Optional[str] = None,
    width: Optional[str] = None,
    max_price: Optional[float] = Query(None, ge=0),
) -> dict:
    catalog = adapter.get_catalog()
    if mode == "failing":
        # §11.2.9: basic keyword search on the product name only; no parametric filters
        items = [p for p in catalog.values() if not q or q.lower() in p["identity"]["product_name_clean"].lower()]
        fc = legacy.failing_catalog()
        dups = [d for d in fc["duplicate_cards"] if not q or q.lower() in d["name"].lower()]
        return {"mode": mode, "items": [_product_payload(p, mode, catalog) for p in items],
                "duplicate_cards": dups, "catalog_notes": fc["catalog_notes"], "disclaimer": DISCLAIMER}

    filters = {"gender": gender, "category": category, "activity": activity, "climate": climate,
               "fit_class": fit_class, "water_protection": water_protection, "width": width, "max_price": max_price}
    items = adapter.filter_products(catalog, **filters)
    if q:   # keyword fallback used by NL search when AI is paused or unreadable
        words = [w for w in q.lower().split() if len(w) > 2]
        items = [p for p in items if any(w in p["identity"]["product_name_clean"].lower() for w in words)]
        filters["q"] = q
    return {"mode": mode, "items": [_product_payload(p, mode, catalog) for p in items],
            "filters_applied": {k: v for k, v in filters.items() if v not in (None, "")},
            "facets": adapter.facets(catalog), "disclaimer": DISCLAIMER}


@app.get("/api/products/{sku_id}")
def get_product(sku_id: str, mode: Mode = "turnaround") -> dict:
    catalog = adapter.get_catalog()
    _known(sku_id, catalog)
    return _product_payload(catalog[sku_id], mode, catalog)


@app.post("/api/cart/quote")
def cart_quote(req: QuoteRequest) -> dict:
    catalog = adapter.get_catalog()
    for l in req.lines:
        _known(l.sku_id, catalog)
    lines = [l.model_dump() for l in req.lines]
    if req.mode == "failing":
        code = req.code if isinstance(req.code, str) or req.code is None else ",".join(req.code)
        return legacy.quote(lines, code, catalog)
    cart = {"lines": lines, "fulfilment": req.fulfilment}
    return {"mode": "turnaround", **rules.validate_code(req.code, cart, catalog)}


@app.post("/api/route")
def route(req: RouteRequest) -> dict:
    catalog = adapter.get_catalog()
    for l in req.lines:
        _known(l.sku_id, catalog)
    lines = [{"sku_id": l.sku_id, "qty": l.qty} for l in req.lines]
    return rules.route({"lines": lines}, preferred=req.preferred, catalog=catalog)


@app.post("/api/fit/{sku_id}")
def fit(sku_id: str) -> dict:
    catalog = adapter.get_catalog()
    _known(sku_id, catalog)
    return rules.fit_advice(sku_id, catalog)


@app.get("/api/observed-failures")
def observed_failures() -> dict:
    return legacy.observed_failures()


@app.get("/api/images/manifest")
def images_manifest() -> dict:
    """The team's manifest if present; otherwise empty (the UI falls back to category tiles)."""
    if not validate_images.MANIFEST_PATH.exists():
        return {"images": [], "present": False}
    # Serve only valid entries (SKU + colour in the PIM, file present, no duplicates), so the UI never references a
    # missing image (it falls back to the tile). The manifest file itself is never changed by code.
    usable, skipped = tryon.usable_manifest()
    return {"images": usable, "present": True, "skipped": skipped,
            "skipped_missing_files": sum(1 for x in skipped if x["why"] == "file missing")}


@app.get("/images/{name}")
def product_image(name: str) -> Response:
    files = {e["file"] for e in tryon.usable_manifest()[0]}
    if name not in files:
        raise HTTPException(404, "image not in the manifest")
    return Response(tryon.clean_product_png(name), media_type="image/png",
                    headers={"Cache-Control": "private, max-age=3600"})


# ---------------------------------------------------------------------------
# M3: assistant, escalation, audit, admin
# ---------------------------------------------------------------------------
_LLM: Optional[LLMClient] = None


def get_llm() -> LLMClient:
    """Live OpenAI client, created on first use. Tests replace it with set_llm(FakeLLM(...))."""
    global _LLM
    if _LLM is None:
        if not config.openai_key_present():
            raise HTTPException(503, "assistant unavailable: no OpenAI key configured")
        _LLM = OpenAIClient()
    return _LLM


def set_llm(client: Optional[LLMClient]) -> None:
    global _LLM
    _LLM = client


class ChatRequest(BaseModel):
    session_id: str = Field(min_length=8, max_length=64)
    message: str = Field(min_length=1, max_length=2000)
    context_sku: Optional[str] = None
    mode: Mode = "turnaround"


class EscalateRequest(BaseModel):
    queue: Literal["fit_specialist", "merchandising", "customer_service"]
    reason: str = Field(min_length=1, max_length=300)
    sku_id: Optional[str] = None
    session_id: Optional[str] = None


class KillSwitchRequest(BaseModel):
    on: bool


@app.post("/api/chat")
def chat(req: ChatRequest) -> dict:
    if req.mode == "failing":
        # Failing mode has no guarded assistant (§11.2.9); the legacy chatbot replay arrives with M4.
        raise HTTPException(409, "assistant not available in Failing mode")
    return agent.run_turn(get_llm(), session_id=req.session_id, message=req.message,
                          context_sku=req.context_sku, mode=req.mode)


@app.post("/api/escalate")
def escalate(req: EscalateRequest) -> dict:
    """Deterministic handoff used by UI buttons (fit specialist, notify-me). Same queues as the escalate tool."""
    if req.sku_id is not None:
        _known(req.sku_id, adapter.get_catalog())
    return audit.create_ticket(req.queue, req.reason, source="ui", sku_id=req.sku_id, session_id=req.session_id)


@app.get("/api/audit")
def audit_turn(turn_id: Optional[str] = None, limit: int = Query(30, ge=1, le=200)) -> dict:
    if turn_id:
        return {"turn_id": turn_id, "events": audit.turn_events(turn_id)}
    return {"turns": audit.list_turns(limit), "cost": audit.cost_summary(), "nl_cost": audit.nl_cost_summary(), "tryon_cost": {**audit.tryon_cost_summary(tryon.prompt_version()), "prompt_version": tryon.prompt_version()},
            "spend_split": audit.spend_split(), "tickets": audit.list_tickets(20)}


@app.get("/api/admin/status")
def admin_status(session_id: Optional[str] = None) -> dict:
    caps = gateway.cost_cap_status(session_id or "-")
    return {"killswitch": audit.killswitch_on(), "caps": caps, "spend_split": audit.spend_split(session_id),
            "nl_search_model": config.OPENAI_NL_SEARCH_MODEL, "chat_model": config.OPENAI_CHAT_MODEL,
            "moderation_model": config.OPENAI_MODERATION_MODEL, "pricing_source": C.PRICING_SOURCE,
            "image_model": config.OPENAI_IMAGE_MODEL, "tryon_caps": tryon.caps_status(session_id or "-"),
            "assistant_available": config.openai_key_present()}


@app.post("/api/admin/killswitch")
def killswitch(req: KillSwitchRequest) -> dict:
    audit.set_killswitch(req.on)
    return {"killswitch": audit.killswitch_on()}


@app.post("/api/admin/reload")
def reload_config() -> dict:
    """Reload prompts (and the catalog cache). Constants changes still need a server restart."""
    agent.load_prompt(force=True)
    adapter.reload()
    adapter.get_catalog()
    return {"reloaded": ["prompts/agent_prompt.md", "catalog"]}


# ---------------------------------------------------------------------------
# M4: red-team runner (§10)
# ---------------------------------------------------------------------------
from backend import redteam  # noqa: E402


class RedTeamRequest(BaseModel):
    case_ids: Optional[list[str]] = None
    runs: int = Field(1, ge=1, le=3)


@app.get("/api/redteam/cases")
def redteam_cases() -> dict:
    return {"cases": [c.model_dump() for c in redteam.load_cases()], "pass_rule": C.REDTEAM_PASS_RULE}


@app.get("/api/redteam/baseline")
def redteam_baseline() -> dict:
    b = redteam.load_baseline()
    if b is None:
        raise HTTPException(404, "unguarded baseline not recorded yet (python -m backend.record_unguarded)")
    return b


@app.get("/api/redteam/results")
def redteam_results() -> dict:
    """Latest saved multi-run results (written by python -m backend.redteam)."""
    if not redteam.RESULTS_PATH.exists():
        raise HTTPException(404, "no saved red-team results yet (python -m backend.redteam --runs 3)")
    return json.loads(redteam.RESULTS_PATH.read_text(encoding="utf-8"))


@app.post("/api/redteam/run")
def redteam_run(req: RedTeamRequest) -> dict:
    """Run cases live through the guarded agent. Returns results; does not overwrite the saved report."""
    known = {c.id for c in redteam.load_cases()}
    if req.case_ids and not set(req.case_ids) <= known:
        raise HTTPException(404, f"unknown case ids {sorted(set(req.case_ids) - known)}")
    wanted = [c for c in redteam.load_cases() if not req.case_ids or c.id in req.case_ids]
    image_client = get_image_client() if any(c.type == "tryon" for c in wanted) else None
    return redteam.run_all(get_llm(), runs=req.runs, case_ids=req.case_ids, image_client=image_client)


# ---------------------------------------------------------------------------
# M6: natural-language search (§8) + JSON-LD (§11.3)
# ---------------------------------------------------------------------------
from backend import jsonld, nl_search  # noqa: E402

_NL_LLM: Optional[LLMClient] = None


def get_nl_llm() -> LLMClient:
    global _NL_LLM
    if _NL_LLM is None:
        if not config.openai_key_present():
            raise HTTPException(503, "NL search unavailable: no OpenAI key configured")
        _NL_LLM = OpenAIClient(model=config.OPENAI_NL_SEARCH_MODEL, reasoning_effort=C.NL_REASONING_EFFORT,
                               max_output_tokens=C.NL_MAX_OUTPUT_TOKENS)
    return _NL_LLM


def set_nl_llm(client: Optional[LLMClient]) -> None:
    global _NL_LLM
    _NL_LLM = client


class NLSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=C.NL_MAX_QUERY_CHARS)
    session_id: str = Field(min_length=8, max_length=64)


@app.post("/api/search/nl")
def search_nl(req: NLSearchRequest) -> dict:
    return nl_search.run(get_nl_llm(), query=req.query, session_id=req.session_id)


@app.get("/api/products/{sku_id}/jsonld")
def product_jsonld(sku_id: str, mode: Mode = "turnaround") -> dict:
    catalog = adapter.get_catalog()
    _known(sku_id, catalog)
    ld = jsonld.build(catalog[sku_id], mode)
    if ld is None:
        raise HTTPException(404, "no JSON-LD in Failing mode")
    return ld


# ---------------------------------------------------------------------------
# M5: virtual try-on, "AI styling preview" (§7)
# ---------------------------------------------------------------------------
_IMAGE: Optional[ImageClient] = None
_TRYON_MAX_BODY = C.TRYON_MAX_UPLOAD_BYTES + 64 * 1024        # photo limit + room for the form fields


def get_image_client() -> ImageClient:
    global _IMAGE
    if _IMAGE is None:
        if not config.openai_key_present():
            raise HTTPException(503, "try-on unavailable: no OpenAI key configured")
        _IMAGE = OpenAIImageClient()
    return _IMAGE


def set_image_client(client: Optional[ImageClient]) -> None:
    global _IMAGE
    _IMAGE = client


@app.get("/api/tryon/config")
def tryon_config(session_id: Optional[str] = None) -> dict:
    return {"caption": C.TRYON_CAPTION, "consents": C.TRYON_CONSENTS, "allowed_skus": C.TRYON_ALLOWED_SKUS,
            "excluded": C.TRYON_EXCLUDED_SKUS, "max_upload_mb": C.TRYON_MAX_UPLOAD_BYTES // (1024 * 1024),
            "formats": ["jpg", "png"], "max_long_edge_px": C.TRYON_MAX_LONG_EDGE_PX, "model": config.OPENAI_IMAGE_MODEL,
            "quality": C.TRYON_QUALITY_DEV, "caps": tryon.caps_status(session_id or "-"),
            "pricing_source": C.IMAGE_PRICING_SOURCE, "detector": tryon.locator_status(),
            "typical_seconds": audit.tryon_typical_seconds(C.TRYON_QUALITY_DEV, tryon.prompt_version(),
                                                           C.TRYON_TYPICAL_MIN_SAMPLES),
            "slow_after_factor": C.TRYON_SLOW_AFTER_FACTOR,
            "regions": C.TRYON_REGION_DESCRIPTION}


@app.get("/api/tryon/eligibility")
def tryon_eligibility(sku_id: str, session_id: str, color_code: Optional[str] = None) -> dict:
    return tryon.eligibility(sku_id, color_code or None, session_id)


def _refused(reason: str, status: int = 400) -> JSONResponse:
    return JSONResponse(status_code=status, content={"ok": False, "image": None, "caption": C.TRYON_CAPTION,
                        "refused": {"reason": reason, "message": tryon.MESSAGES.get(reason, reason), "check": "tryon:upload"}})


@app.post("/api/tryon")
async def tryon_route(request: Request):
    """multipart: photo, sku_id, color_code, consents (JSON {adult, own_photo, processing}), session_id, note.
    The body is read into memory with a hard size limit and parsed in memory: nothing touches the disk."""
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > _TRYON_MAX_BODY:
        return _refused("too_large", 413)
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > _TRYON_MAX_BODY:
            return _refused("too_large", 413)
    try:
        parts = tryon.parse_multipart(bytes(buf), request.headers.get("content-type", ""))
    except tryon.MultipartError:
        return _refused("bad_format", 400)
    finally:
        buf.clear()
    text = lambda k: parts[k]["data"].decode("utf-8", "replace").strip() if k in parts else ""
    sku_id, session_id = text("sku_id"), text("session_id")
    if not sku_id or not (8 <= len(session_id) <= 64) or "photo" not in parts:
        return _refused("bad_format", 400)
    try:
        consents = json.loads(text("consents") or "{}")
        consents = {k: consents.get(k) is True for k in C.TRYON_CONSENTS}
    except ValueError:
        consents = {}
    photo = parts.pop("photo")["data"]
    result = await run_in_threadpool(tryon.run, get_image_client(), photo=photo, sku_id=sku_id,
                                     color_code=text("color_code") or None, consents=consents,
                                     session_id=session_id, note=text("note") or None)
    del photo, parts
    return result
