"""Helpers for `npm run record` (CLAUDE.md §13). Only ever touches a DISPOSABLE recording audit DB.

    AUDIT_DB_PATH=/tmp/rec.db python -m backend.replay_support seed-cap --session replay-cap-demo

seed-cap marks one session as having used its try-on previews, so the over-budget screen can be recorded without
generating (or paying for) any preview. It writes the session row only (cost 0, no daily budget change), and it
refuses to run against the app's own audit DB.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from backend import audit, config


def seed_cap(session_id: str) -> int:
    db = os.getenv("AUDIT_DB_PATH")
    if not db or Path(db).expanduser().resolve() == (config.BACKEND_DIR / "audit.db").resolve():
        raise SystemExit("seed-cap only runs against a disposable recording DB (set AUDIT_DB_PATH to a temp file)")
    audit.configure(db)
    n = config.MAX_TRYON_PER_SESSION
    with audit._conn() as c:                                     # noqa: SLF001 - recording helper, same module family
        c.execute("INSERT INTO sessions(session_id, created_ts, tryon_count, tryon_spend_usd) VALUES (?,?,?,0) "
                  "ON CONFLICT(session_id) DO UPDATE SET tryon_count=excluded.tryon_count",
                  (session_id, audit.now_iso(), n))
    return n


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seed-cap")
    s.add_argument("--session", required=True)
    a = ap.parse_args()
    n = seed_cap(a.session)
    print(f"session {a.session}: {n} previews marked as used (no preview generated, cost 0)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
