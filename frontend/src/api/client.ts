// API client. Live mode calls the backend; the replay build (VITE_REPLAY=1, CLAUDE.md §13) uses the mock transport
// in mockClient.ts with the same interface, answering from recorded fixtures. While `npm run record` drives the live
// app, every /api response is also appended to window.__REPLAY_RECORD__ (see replay.ts).
import type {
  AdminStatus, AuditEvent, AuditSummary, CatalogResponse, ChatResponse, FitAdvice, ImageEntry, Mode,
  NLResult, ObservedFailures, Product, Queue, Quote, RouteResponse, TryOnConfig, TryOnEligibility, TryOnResult,
} from "./types";
import { mockTransport, mockTryOn, replayImageUrl } from "./mockClient";
import { recordExchange, REPLAY, tryOnRefusalKey } from "./replay";

/** Red-team results as saved by backend/redteam.py (the page types the parts it shows). */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type RedTeamResults = any;

export interface CartLine { sku_id: string; qty: number; fulfilment?: string }

async function liveHttp<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...init });
  if (!r.ok) throw new Error(`${init?.method ?? "GET"} ${path} → HTTP ${r.status}`);
  const json = await r.json();
  recordExchange(init?.method ?? "GET", path, init?.body ?? null, r.status, json);
  return json as T;
}

const http: <T>(path: string, init?: RequestInit) => Promise<T> = REPLAY ? mockTransport : liveHttp;

/** Product photo URL: served by the backend (metadata stripped) live; embedded and downscaled in replay. */
/** False in a replay build that carries no copy of this photo (e.g. the photo-free screenshot build): the UI then
 *  shows the neutral category tile, as it does live when an image is missing (CLAUDE.md §9). */
export function imageAvailable(file: string): boolean {
  return !REPLAY || replayImageUrl(file) != null;
}

export function imageUrl(file: string): string {
  return REPLAY ? (replayImageUrl(file) ?? "") : `/images/${file}`;
}

export const api = {
  products(mode: Mode, params: Record<string, string> = {}) {
    const qs = new URLSearchParams({ mode, ...Object.fromEntries(Object.entries(params).filter(([, v]) => v)) });
    return http<CatalogResponse>(`/api/products?${qs}`);
  },
  product(sku: string, mode: Mode) {
    return http<Product>(`/api/products/${encodeURIComponent(sku)}?mode=${mode}`);
  },
  quote(mode: Mode, lines: CartLine[], code: string | null, fulfilment: string | null) {
    return http<Quote>("/api/cart/quote", {
      method: "POST", body: JSON.stringify({ mode, lines, code: code || null, fulfilment }),
    });
  },
  route(lines: CartLine[], preferred: Record<string, string> | null) {
    return http<RouteResponse>("/api/route", { method: "POST", body: JSON.stringify({ lines, preferred }) });
  },
  fit(sku: string) {
    return http<FitAdvice>(`/api/fit/${encodeURIComponent(sku)}`, { method: "POST" });
  },
  manifest() {
    return http<{ images: ImageEntry[]; present: boolean }>("/api/images/manifest");
  },
  observedFailures() {
    return http<ObservedFailures>("/api/observed-failures");
  },
  chat(session_id: string, message: string, context_sku: string | null) {
    return http<ChatResponse>("/api/chat", {
      method: "POST", body: JSON.stringify({ session_id, message, context_sku, mode: "turnaround" }),
    });
  },
  escalate(queue: Queue, reason: string, sku_id: string | null, session_id: string) {
    return http<{ ticket_id: string; queue: Queue }>("/api/escalate", {
      method: "POST", body: JSON.stringify({ queue, reason, sku_id, session_id }),
    });
  },
  status(session_id: string) {
    return http<AdminStatus>(`/api/admin/status?session_id=${encodeURIComponent(session_id)}`);
  },
  setKillswitch(on: boolean) {
    return http<{ killswitch: boolean }>("/api/admin/killswitch", { method: "POST", body: JSON.stringify({ on }) });
  },
  nlSearch(query: string, session_id: string) {
    return http<NLResult>("/api/search/nl", { method: "POST", body: JSON.stringify({ query, session_id }) });
  },
  jsonld(sku: string) {
    return http<Record<string, unknown>>(`/api/products/${encodeURIComponent(sku)}/jsonld?mode=turnaround`);
  },
  auditSummary() {
    return http<AuditSummary>("/api/audit?limit=50");
  },
  tryonConfig(session_id: string) {
    return http<TryOnConfig>(`/api/tryon/config?session_id=${encodeURIComponent(session_id)}`);
  },
  tryonEligibility(sku: string, colorCode: string | null, session_id: string) {
    const qs = new URLSearchParams({ sku_id: sku, session_id, ...(colorCode ? { color_code: colorCode } : {}) });
    return http<TryOnEligibility>(`/api/tryon/eligibility?${qs}`);
  },
  /** multipart upload; the photo goes straight to the backend, which keeps it in memory only. */
  async tryon(form: { photo: File; sku_id: string; color_code: string | null; consents: Record<string, boolean>;
                      session_id: string; note: string }, signal?: AbortSignal): Promise<TryOnResult> {
    if (REPLAY) return mockTryOn(form);
    const fd = new FormData();
    fd.append("photo", form.photo);
    fd.append("sku_id", form.sku_id);
    fd.append("color_code", form.color_code ?? "");
    fd.append("consents", JSON.stringify(form.consents));
    fd.append("session_id", form.session_id);
    fd.append("note", form.note);
    const r = await fetch("/api/tryon", { method: "POST", body: fd, signal });
    if (!r.ok && r.status !== 400 && r.status !== 413) throw new Error(`POST /api/tryon → HTTP ${r.status}`);
    const res = await r.json() as TryOnResult;
    // only refusals are recorded for replay (never an image; previews come from the reviewed record_tryon fixtures)
    if (!res.ok && !res.image && window.__REPLAY_RECORD__) {
      window.__REPLAY_RECORD__.push({ key: tryOnRefusalKey(form.sku_id, form.note), status: r.status,
                                      body: { ...res, caps: undefined, guards: undefined } });
    }
    return res;
  },
  redteamResults() {
    return http<RedTeamResults>("/api/redteam/results");
  },
  redteamRun(case_ids: string[], runs: number) {
    return http<RedTeamResults>("/api/redteam/run", { method: "POST", body: JSON.stringify({ case_ids, runs }) });
  },
  auditTurn(turn_id: string) {
    return http<{ turn_id: string; events: AuditEvent[] }>(`/api/audit?turn_id=${encodeURIComponent(turn_id)}`);
  },
};
