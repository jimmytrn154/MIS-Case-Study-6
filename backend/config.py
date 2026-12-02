"""Environment configuration. Business numbers do NOT live here — see constants.py."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent
REPO_ROOT = BACKEND_DIR.parent
DATA_DIR = BACKEND_DIR / "data"
DOCS_DIR = REPO_ROOT / "docs"


def inside_repo(path) -> bool:
    """True if `path` (existing or not) is the repo or anywhere inside it. Compares real files, not spellings:
    `~` is expanded, symlinks are followed, and the check holds on case-insensitive file systems (macOS), where
    "/users/.../mis-case-study-6/x.png" is inside the repo too. Personal photos and their outputs must stay outside."""
    p = Path(path).expanduser().resolve()
    for anc in (p, *p.parents):
        try:
            if anc.exists() and os.path.samefile(anc, REPO_ROOT):
                return True
        except OSError:
            continue
    return False

load_dotenv(BACKEND_DIR / ".env")

from backend import constants as _C  # noqa: E402

# Model IDs come from env (CLAUDE.md §1); the confirmed defaults live in constants.py.
OPENAI_CHAT_MODEL = os.getenv("OPENAI_CHAT_MODEL") or _C.DEFAULT_CHAT_MODEL
OPENAI_NL_SEARCH_MODEL = os.getenv("OPENAI_NL_SEARCH_MODEL") or _C.DEFAULT_NL_SEARCH_MODEL
OPENAI_MODERATION_MODEL = os.getenv("OPENAI_MODERATION_MODEL") or _C.DEFAULT_MODERATION_MODEL
OPENAI_IMAGE_MODEL = os.getenv("OPENAI_IMAGE_MODEL") or _C.DEFAULT_IMAGE_MODEL

AUDIT_DB_PATH = Path(os.getenv("AUDIT_DB_PATH") or (BACKEND_DIR / "audit.db"))
PROMPTS_DIR = BACKEND_DIR / "prompts"


def cost_cap_override() -> bool:
    """Admin override for development days: CHAT_COST_CAP_OVERRIDE=1. Off by default."""
    return os.getenv("CHAT_COST_CAP_OVERRIDE", "0").strip().lower() in ("1", "true", "yes", "on")

# Try-on caps (§7): separate from the chat caps. Defaults in constants.py; env may override.
MAX_TRYON_PER_SESSION = int(os.getenv("MAX_TRYON_PER_SESSION") or _C.MAX_TRYON_PER_SESSION)
DAILY_BUDGET_USD = float(os.getenv("DAILY_BUDGET_USD") or _C.TRYON_DAILY_BUDGET_USD)


def openai_key_present() -> bool:
    """True if a key is configured. Never return or log the key itself."""
    return bool(os.getenv("OPENAI_API_KEY"))
