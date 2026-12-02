// Replay mode (CLAUDE.md §13): the single-file build serves recorded API responses instead of calling the backend.
// The same request key is used when recording (live app, `npm run record`) and when replaying, so a replayed
// screen shows exactly what the backend returned. Nothing here computes prices, stock or rules.

export const REPLAY = import.meta.env.VITE_REPLAY === "1";

/** Thrown in replay when a request was not recorded; screens show "Not recorded in replay", never an invented answer. */
export class ReplayMiss extends Error {
  constructor(public key: string) {
    super("Not recorded in replay");
  }
}

function stable(v: unknown): unknown {
  if (Array.isArray(v)) return v.map(stable);
  if (v && typeof v === "object") {
    return Object.fromEntries(Object.keys(v as object).sort()
      .filter((k) => k !== "session_id")
      .map((k) => [k, stable((v as Record<string, unknown>)[k])]));
  }
  return v;
}

/** METHOD path?sorted-query | body — session ids are dropped (each browser tab has its own). */
export function replayKey(method: string, path: string, body?: BodyInit | null, variant?: string | null): string {
  const [p, q = ""] = path.split("?");
  const qs = new URLSearchParams(q);
  qs.delete("session_id");
  const query = [...qs.entries()].sort(([a], [b]) => a.localeCompare(b)).map(([k, v]) => `${k}=${v}`).join("&");
  let b = "";
  if (typeof body === "string" && body) {
    try { b = JSON.stringify(stable(JSON.parse(body))); } catch { b = body; }
  }
  return `${method.toUpperCase()} ${p}${query ? "?" + query : ""}${b ? " " + b : ""}${variant ? " #" + variant : ""}`;
}

export interface RecordedExchange { key: string; status: number; body: unknown }

declare global {
  interface Window {
    /** set by the recorder (Playwright) before the app loads; the live client appends every /api response */
    __REPLAY_RECORD__?: RecordedExchange[];
    /** recorder-only tag added to keys (e.g. "capped" for the over-budget state) */
    __REPLAY_VARIANT__?: string | null;
  }
}

export function recordExchange(method: string, path: string, body: BodyInit | null | undefined, status: number, json: unknown) {
  const log = typeof window !== "undefined" ? window.__REPLAY_RECORD__ : undefined;
  if (log) log.push({ key: replayKey(method, path, body, window.__REPLAY_VARIANT__), status, body: json });
}

/** Key for a recorded try-on REFUSAL (the multipart upload itself is never recorded, and images never are). */
export const tryOnRefusalKey = (sku_id: string, note: string) =>
  replayKey("POST", "/api/tryon", JSON.stringify({ note: note.trim(), sku_id }));
