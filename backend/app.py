"""FastAPI app. Run from repo root: uvicorn backend.app:app --reload"""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend import config

app = FastAPI(title="UA Turnaround Storefront Prototype (academic)", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "disclaimer": "Academic prototype — not affiliated with Under Armour. Store stock is simulated.",
        "openai_key_configured": config.openai_key_present(),
        "models_configured": {
            "chat": bool(config.OPENAI_CHAT_MODEL),
            "image": bool(config.OPENAI_IMAGE_MODEL),
            "moderation": bool(config.OPENAI_MODERATION_MODEL),
        },
    }
