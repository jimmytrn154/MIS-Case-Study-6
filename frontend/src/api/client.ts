// Real API client. A mock client with the same interface serves recorded fixtures in M7 (replay mode).
import type {
  CatalogResponse, FitAdvice, ImageEntry, Mode, ObservedFailures, Product, Quote, RouteResponse,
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
};
