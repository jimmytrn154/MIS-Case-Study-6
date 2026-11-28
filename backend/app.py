"""FastAPI app. Run from repo root: uvicorn backend.app:app --reload"""
from __future__ import annotations

import json
from contextlib import asynccontextmanager
from typing import Literal, Optional, Union

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend import adapter, config, legacy, rules
from backend import constants as C

IMAGES_DIR = config.DATA_DIR / "images"
MANIFEST_PATH = config.DATA_DIR / "images_manifest.json"
DISCLAIMER = "Academic prototype — not affiliated with Under Armour. Store stock is simulated."

Mode = Literal["failing", "turnaround"]


@asynccontextmanager
async def lifespan(_app: FastAPI):
    adapter.get_catalog()   # fails fast if a §3.3 invariant is broken
    legacy.observed_failures()
    yield


app = FastAPI(title="UA Turnaround Storefront Prototype (academic)", version="0.2.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Product images are added by the team later (TODO(images)); the folder may not exist yet.
if IMAGES_DIR.is_dir():
    app.mount("/images", StaticFiles(directory=IMAGES_DIR), name="images")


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
               "fit_class": fit_class, "water_protection": water_protection, "max_price": max_price}
    items = adapter.filter_products(catalog, **filters)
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
    if not MANIFEST_PATH.exists():
        return {"images": [], "present": False}
    data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    images = data if isinstance(data, list) else data.get("images", [])
    return {"images": images, "present": True}
