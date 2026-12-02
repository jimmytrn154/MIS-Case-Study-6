"""SQLite audit log, budget counters, tickets and the kill switch (CLAUDE.md §6.3-§6.4).

Only PII-masked text is ever stored. The API key is never stored.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from backend import config

_LOCK = threading.Lock()
_DB_PATH: Optional[Path] = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL, turn_id TEXT, session_id TEXT, mode TEXT,
  kind TEXT NOT NULL,       -- user_msg|model_call|tool_call|tool_result|guard|final|tryon|nl_search|moderation|escalation
  payload_json TEXT NOT NULL, cost_usd REAL NOT NULL DEFAULT 0, latency_ms INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_events_turn ON events(turn_id);
CREATE TABLE IF NOT EXISTS budget (
  date TEXT PRIMARY KEY, tryon_count INTEGER NOT NULL DEFAULT 0,
  spend_usd REAL NOT NULL DEFAULT 0, chat_spend_usd REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sessions (
  session_id TEXT PRIMARY KEY, created_ts TEXT NOT NULL, spend_usd REAL NOT NULL DEFAULT 0,
  turns INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS tickets (
  ticket_id TEXT PRIMARY KEY, ts TEXT NOT NULL, queue TEXT NOT NULL, reason TEXT NOT NULL,
  sku_id TEXT, session_id TEXT, turn_id TEXT, source TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def configure(path: Optional[Path] = None) -> None:
    """Point the audit log at a database file (tests use a temp file) and create tables."""
    global _DB_PATH
    _DB_PATH = Path(path) if path else config.AUDIT_DB_PATH
    with _conn() as c:
        c.executescript(SCHEMA)
        # M5 migration: try-on spend and counts are kept apart from chat spend (separate caps).
        for table, col, ddl in (("sessions", "tryon_count", "INTEGER NOT NULL DEFAULT 0"),
                                ("sessions", "tryon_spend_usd", "REAL NOT NULL DEFAULT 0"),
                                ("budget", "tryon_spend_usd", "REAL NOT NULL DEFAULT 0")):
            if col not in {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")


def ensure_configured() -> None:
    """Configure the default database unless a path was already set (tests set a temp file first)."""
    if _DB_PATH is None:
        configure()


@contextmanager
def _conn():
    if _DB_PATH is None:
        configure()
    with _LOCK:
        c = sqlite3.connect(_DB_PATH)
        c.row_factory = sqlite3.Row
        try:
            yield c
            c.commit()
        finally:
            c.close()


def new_id(prefix: str = "") -> str:
    return prefix + uuid.uuid4().hex[:12]


# --- events -----------------------------------------------------------------
def log_event(kind: str, payload: Any, *, turn_id: Optional[str] = None, session_id: Optional[str] = None,
              mode: str = "turnaround", cost_usd: float = 0.0, latency_ms: int = 0) -> None:
    with _conn() as c:
        c.execute("INSERT INTO events(ts, turn_id, session_id, mode, kind, payload_json, cost_usd, latency_ms) "
                  "VALUES (?,?,?,?,?,?,?,?)",
                  (now_iso(), turn_id, session_id, mode, kind, json.dumps(payload, default=str), cost_usd, latency_ms))


def turn_events(turn_id: str) -> list[dict]:
    with _conn() as c:
        rows = c.execute("SELECT * FROM events WHERE turn_id=? ORDER BY id", (turn_id,)).fetchall()
    return [{**dict(r), "payload": json.loads(r["payload_json"])} for r in rows]


def list_turns(limit: int = 30) -> list[dict]:
    """One row per turn: first user message, final verdict, total cost and latency."""
    with _conn() as c:
        rows = c.execute(
            """SELECT turn_id, MIN(ts) AS ts, MAX(session_id) AS session_id,
                      SUM(cost_usd) AS cost_usd, SUM(CASE WHEN kind='model_call' THEN 1 ELSE 0 END) AS model_calls,
                      SUM(CASE WHEN kind='tool_call' THEN 1 ELSE 0 END) AS tool_calls,
                      SUM(CASE WHEN kind='model_call' THEN latency_ms ELSE 0 END) AS model_latency_ms
               FROM events WHERE turn_id IS NOT NULL GROUP BY turn_id ORDER BY MIN(id) DESC LIMIT ?""",
            (limit,)).fetchall()
        out = []
        for r in rows:
            first = c.execute("SELECT payload_json FROM events WHERE turn_id=? AND kind='user_msg' ORDER BY id LIMIT 1",
                              (r["turn_id"],)).fetchone()
            final = c.execute("SELECT payload_json FROM events WHERE turn_id=? AND kind='final' ORDER BY id DESC LIMIT 1",
                              (r["turn_id"],)).fetchone()
            label, kind = (json.loads(first["payload_json"]).get("text") if first else None), "chat"
            if first is None:
                req = c.execute("SELECT kind, payload_json FROM events WHERE turn_id=? AND kind IN ('tryon','nl_search') "
                                "ORDER BY id LIMIT 1", (r["turn_id"],)).fetchone()
                if req is not None:
                    p = json.loads(req["payload_json"])
                    kind = req["kind"]
                    label = (f"Try-on {p.get('sku_id')} {p.get('color_code') or ''} ({p.get('quality')})".strip()
                             if kind == "tryon" else f"NL search: {p.get('text', '')}")
            out.append({**dict(r), "kind": kind, "user_msg": label,
                        "final": json.loads(final["payload_json"]) if final else None})
    return out


def cost_summary() -> dict:
    """Measured cost per completed chat turn (turns that reached the model)."""
    with _conn() as c:
        rows = c.execute(
            """SELECT turn_id, SUM(cost_usd) AS cost, SUM(CASE WHEN kind='model_call' THEN 1 ELSE 0 END) AS calls
               FROM events WHERE turn_id IS NOT NULL GROUP BY turn_id HAVING calls > 0""").fetchall()
    costs = sorted(r["cost"] for r in rows)
    if not costs:
        return {"turns": 0, "mean_usd": None, "median_usd": None, "min_usd": None, "max_usd": None, "total_usd": 0.0}
    n = len(costs)
    median = costs[n // 2] if n % 2 else (costs[n // 2 - 1] + costs[n // 2]) / 2
    return {"turns": n, "mean_usd": round(sum(costs) / n, 6), "median_usd": round(median, 6),
            "min_usd": round(costs[0], 6), "max_usd": round(costs[-1], 6), "total_usd": round(sum(costs), 6)}


def spend_split(session_id: Optional[str] = None) -> dict:
    """Chat vs NL-search vs try-on spend today (UTC) and for one session, from the audit events."""
    d = today()
    with _conn() as c:
        def q(where: str, args: tuple) -> dict:
            rows = c.execute(f"SELECT kind, SUM(cost_usd) AS s FROM events WHERE kind IN ('model_call','nl_search','tryon') "
                             f"AND {where} GROUP BY kind", args).fetchall()
            got = {r["kind"]: round(r["s"] or 0.0, 6) for r in rows}
            return {"chat_usd": got.get("model_call", 0.0), "nl_search_usd": got.get("nl_search", 0.0),
                    "tryon_usd": got.get("tryon", 0.0)}
        out = {"today": q("substr(ts,1,10)=?", (d,))}
        if session_id:
            out["session"] = q("session_id=?", (session_id,))
    return out


def nl_cost_summary() -> dict:
    """Measured cost per NL query (queries that reached the model)."""
    with _conn() as c:
        rows = c.execute("SELECT turn_id, SUM(cost_usd) AS cost FROM events WHERE kind='nl_search' AND turn_id IS NOT NULL "
                         "GROUP BY turn_id HAVING SUM(CASE WHEN payload_json LIKE '%\"stage\": \"model_call\"%' THEN 1 ELSE 0 END) > 0").fetchall()
    costs = sorted(r["cost"] for r in rows)
    if not costs:
        return {"queries": 0, "mean_usd": None, "median_usd": None, "total_usd": 0.0}
    n = len(costs)
    median = costs[n // 2] if n % 2 else (costs[n // 2 - 1] + costs[n // 2]) / 2
    return {"queries": n, "mean_usd": round(sum(costs) / n, 7), "median_usd": round(median, 7),
            "min_usd": round(costs[0], 7), "max_usd": round(costs[-1], 7), "total_usd": round(sum(costs), 6)}


def tryon_typical_seconds(quality: str, prompt_version: str, min_samples: int) -> Optional[int]:
    """Median wall time of successful previews (whole request: checks, model call(s), moderation, watermark) for one
    quality and prompt version, rounded to whole seconds. None below `min_samples` measurements (never a guess)."""
    with _conn() as c:
        rows = c.execute("SELECT payload_json FROM events WHERE kind='tryon' AND "
                         "payload_json LIKE '%\"stage\": \"final\"%'").fetchall()
    ms = []
    for r in rows:
        p = json.loads(r["payload_json"])
        if p.get("ok") and p.get("quality") == quality and p.get("prompt_version") == prompt_version \
                and isinstance(p.get("total_ms"), int):
            ms.append(p["total_ms"])
    if len(ms) < min_samples:
        return None
    ms.sort()
    n = len(ms)
    median = ms[n // 2] if n % 2 else (ms[n // 2 - 1] + ms[n // 2]) / 2
    return max(1, round(median / 1000))


def tryon_cost_summary(prompt_version: Optional[str] = None) -> dict:
    """Measured cost per try-on preview (image-model calls), overall and per quality, from the audit log.
    prompt_version: count only calls made with that prompt (the shipped one), so older probes don't skew it."""
    with _conn() as c:
        rows = c.execute("SELECT payload_json, cost_usd, latency_ms FROM events WHERE kind='tryon' AND "
                         "payload_json LIKE '%\"stage\": \"model_call\"%'").fetchall()
    def stats(xs: list[tuple[float, int]]) -> dict:
        costs = sorted(x[0] for x in xs)
        if not costs:
            return {"previews": 0, "mean_usd": None, "median_usd": None, "total_usd": 0.0}
        n = len(costs)
        median = costs[n // 2] if n % 2 else (costs[n // 2 - 1] + costs[n // 2]) / 2
        return {"previews": n, "mean_usd": round(sum(costs) / n, 6), "median_usd": round(median, 6),
                "min_usd": round(costs[0], 6), "max_usd": round(costs[-1], 6), "total_usd": round(sum(costs), 6),
                "mean_latency_ms": int(sum(x[1] for x in xs) / n)}
    by_q: dict[str, list] = {}
    for r in rows:
        payload = json.loads(r["payload_json"])
        if prompt_version and payload.get("prompt_version") != prompt_version:
            continue
        q = payload.get("quality", "?")
        by_q.setdefault(q, []).append((r["cost_usd"], r["latency_ms"]))
    return {"all": stats([x for v in by_q.values() for x in v]), "by_quality": {q: stats(v) for q, v in sorted(by_q.items())}}


# --- recent history for context ---------------------------------------------
def session_history(session_id: str, turns: int) -> list[dict]:
    """Last N (user masked text, final answer) pairs for a session, oldest first."""
    with _conn() as c:
        ids = [r["turn_id"] for r in c.execute(
            "SELECT turn_id FROM events WHERE session_id=? AND kind='final' ORDER BY id DESC LIMIT ?",
            (session_id, turns)).fetchall()]
    pairs = []
    for tid in reversed(ids):
        ev = turn_events(tid)
        user = next((e["payload"]["text"] for e in ev if e["kind"] == "user_msg"), None)
        final = next((e["payload"]["output"]["answer"] for e in reversed(ev) if e["kind"] == "final"), None)
        if user and final:
            pairs.append({"user": user, "assistant": final})
    return pairs


# --- spend --------------------------------------------------------------------
def add_chat_spend(session_id: str, cost: float) -> None:
    d = today()
    with _conn() as c:
        c.execute("INSERT INTO budget(date, chat_spend_usd, spend_usd) VALUES (?,?,?) "
                  "ON CONFLICT(date) DO UPDATE SET chat_spend_usd=chat_spend_usd+excluded.chat_spend_usd, "
                  "spend_usd=spend_usd+excluded.spend_usd", (d, cost, cost))
        c.execute("INSERT INTO sessions(session_id, created_ts, spend_usd) VALUES (?,?,?) "
                  "ON CONFLICT(session_id) DO UPDATE SET spend_usd=spend_usd+excluded.spend_usd",
                  (session_id, now_iso(), cost))


def add_tryon_spend(session_id: str, cost: float, count: bool = True) -> None:
    """One image-model call: counts toward the try-on caps only (never the chat caps). count=False for a retry
    inside the same request: its cost is added, but it is not another preview."""
    d = today()
    n = 1 if count else 0
    with _conn() as c:
        c.execute("INSERT INTO budget(date, tryon_count, tryon_spend_usd, spend_usd) VALUES (?,?,?,?) "
                  "ON CONFLICT(date) DO UPDATE SET tryon_count=tryon_count+excluded.tryon_count, "
                  "tryon_spend_usd=tryon_spend_usd+excluded.tryon_spend_usd, spend_usd=spend_usd+excluded.spend_usd",
                  (d, n, cost, cost))
        c.execute("INSERT INTO sessions(session_id, created_ts, tryon_count, tryon_spend_usd) VALUES (?,?,?,?) "
                  "ON CONFLICT(session_id) DO UPDATE SET tryon_count=tryon_count+excluded.tryon_count, "
                  "tryon_spend_usd=tryon_spend_usd+excluded.tryon_spend_usd", (session_id, now_iso(), n, cost))


def session_tryon_count(session_id: str) -> int:
    with _conn() as c:
        r = c.execute("SELECT tryon_count FROM sessions WHERE session_id=?", (session_id,)).fetchone()
    return int(r["tryon_count"]) if r else 0


def daily_tryon(date: Optional[str] = None) -> dict:
    with _conn() as c:
        r = c.execute("SELECT tryon_count, tryon_spend_usd FROM budget WHERE date=?", (date or today(),)).fetchone()
    return {"count": int(r["tryon_count"]) if r else 0, "spend_usd": float(r["tryon_spend_usd"]) if r else 0.0}


def count_turn(session_id: str) -> None:
    with _conn() as c:
        c.execute("INSERT INTO sessions(session_id, created_ts, turns) VALUES (?,?,1) "
                  "ON CONFLICT(session_id) DO UPDATE SET turns=turns+1", (session_id, now_iso()))


def session_spend(session_id: str) -> float:
    with _conn() as c:
        r = c.execute("SELECT spend_usd FROM sessions WHERE session_id=?", (session_id,)).fetchone()
    return float(r["spend_usd"]) if r else 0.0


def daily_chat_spend(date: Optional[str] = None) -> float:
    with _conn() as c:
        r = c.execute("SELECT chat_spend_usd FROM budget WHERE date=?", (date or today(),)).fetchone()
    return float(r["chat_spend_usd"]) if r else 0.0


# --- tickets ------------------------------------------------------------------
def create_ticket(queue: str, reason: str, *, source: str, sku_id: Optional[str] = None,
                  session_id: Optional[str] = None, turn_id: Optional[str] = None) -> dict:
    ticket_id = "T-" + uuid.uuid4().hex[:6].upper()
    with _conn() as c:
        c.execute("INSERT INTO tickets VALUES (?,?,?,?,?,?,?,?)",
                  (ticket_id, now_iso(), queue, reason, sku_id, session_id, turn_id, source))
    log_event("escalation", {"ticket_id": ticket_id, "queue": queue, "reason": reason, "sku_id": sku_id,
                             "source": source}, turn_id=turn_id, session_id=session_id)
    return {"ticket_id": ticket_id, "queue": queue}


def list_tickets(limit: int = 50) -> list[dict]:
    with _conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM tickets ORDER BY ts DESC LIMIT ?", (limit,)).fetchall()]


# --- kill switch --------------------------------------------------------------
def killswitch_on() -> bool:
    with _conn() as c:
        r = c.execute("SELECT value FROM settings WHERE key='killswitch'").fetchone()
    return bool(r and r["value"] == "on")


def set_killswitch(on: bool) -> None:
    with _conn() as c:
        c.execute("INSERT INTO settings(key, value) VALUES ('killswitch', ?) "
                  "ON CONFLICT(key) DO UPDATE SET value=excluded.value", ("on" if on else "off",))
    log_event("guard", {"check": "killswitch", "verdict": "fix", "detail": f"kill switch set {'on' if on else 'off'}"})
