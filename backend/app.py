"""FastAPI app. Run from repo root: uvicorn backend.app:app --reload"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend import adapter, config


@asynccontextmanager
async def lifespan(_app: FastAPI):
    adapter.get_catalog()   # fails fast if a §3.3 invariant is broken
    yield


app = FastAPI(title="UA Turnaround Storefront Prototype (academic)", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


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
        "disclaimer": "Academic prototype — not affiliated with Under Armour. Store stock is simulated.",
        "openai_key_configured": config.openai_key_present(),
        "models_configured": {
            "chat": bool(config.OPENAI_CHAT_MODEL),
            "image": bool(config.OPENAI_IMAGE_MODEL),
            "moderation": bool(config.OPENAI_MODERATION_MODEL),
        },
    }
