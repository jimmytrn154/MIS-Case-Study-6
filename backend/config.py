"""Environment configuration. Business numbers do NOT live here — see constants.py."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent
REPO_ROOT = BACKEND_DIR.parent
DATA_DIR = BACKEND_DIR / "data"
DOCS_DIR = REPO_ROOT / "docs"

load_dotenv(BACKEND_DIR / ".env")

# Model IDs come only from env (CLAUDE.md §1). TODO(confirm): set real IDs in M3.
OPENAI_CHAT_MODEL = os.getenv("OPENAI_CHAT_MODEL", "")
OPENAI_IMAGE_MODEL = os.getenv("OPENAI_IMAGE_MODEL", "")
OPENAI_MODERATION_MODEL = os.getenv("OPENAI_MODERATION_MODEL", "")

MAX_TRYON_PER_SESSION = int(os.getenv("MAX_TRYON_PER_SESSION", "3"))
DAILY_BUDGET_USD = float(os.getenv("DAILY_BUDGET_USD", "10"))


def openai_key_present() -> bool:
    """True if a key is configured. Never return or log the key itself."""
    return bool(os.getenv("OPENAI_API_KEY"))
