// Real API client. A mock client with the same interface serves recorded fixtures in M7 (replay mode).
import type {
  AdminStatus, AuditEvent, AuditSummary, CatalogResponse, ChatResponse, FitAdvice, ImageEntry, Mode,
  NLResult, ObservedFailures, Product, Queue, Quote, RouteResponse, TryOnConfig, TryOnEligibility, TryOnResult,
} from "./types";

export interface CartLine { sku_id: string; qty: number; fulfilment?: string }

async function http<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...init });
  if (!r.ok) throw new Error(`${init?.method ?? "GET"} ${path} → HTTP ${r.status}`);
  return r.json() as Promise<T>;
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
    const fd = new FormData();
    fd.append("photo", form.photo);
    fd.append("sku_id", form.sku_id);
    fd.append("color_code", form.color_code ?? "");
    fd.append("consents", JSON.stringify(form.consents));
    fd.append("session_id", form.session_id);
    fd.append("note", form.note);
    const r = await fetch("/api/tryon", { method: "POST", body: fd, signal });
    if (!r.ok && r.status !== 400 && r.status !== 413) throw new Error(`POST /api/tryon → HTTP ${r.status}`);
    return r.json() as Promise<TryOnResult>;
  },
  auditTurn(turn_id: string) {
    return http<{ turn_id: string; events: AuditEvent[] }>(`/api/audit?turn_id=${encodeURIComponent(turn_id)}`);
  },
};
