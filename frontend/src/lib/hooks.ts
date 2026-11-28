import { useEffect, useState } from "react";
import { api, type CartLine } from "../api/client";
import type { CatalogResponse, FitAdvice, Product, Quote, RouteResponse } from "../api/types";
import { useStore } from "../store/useStore";

export function useAsync<T>(fn: () => Promise<T>, deps: unknown[]) {
  const [state, setState] = useState<{ data: T | null; error: string | null; loading: boolean }>(
    { data: null, error: null, loading: true });
  useEffect(() => {
    let alive = true;
    setState((s) => ({ ...s, loading: true }));
    fn().then(
      (data) => alive && setState({ data, error: null, loading: false }),
      (e: Error) => alive && setState({ data: null, error: e.message, loading: false }),
    );
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return state;
}

export function useCatalog(params: Record<string, string>) {
  const mode = useStore((s) => s.mode);
  const cache = useStore((s) => s.cacheProducts);
  return useAsync<CatalogResponse>(async () => {
    const r = await api.products(mode, params);
    cache(r.items);
    return r;
  }, [mode, JSON.stringify(params)]);
}

export function useProduct(sku: string) {
  const mode = useStore((s) => s.mode);
  const cache = useStore((s) => s.cacheProducts);
  return useAsync<Product>(async () => {
    const p = await api.product(sku, mode);
    cache([p]);
    return p;
  }, [sku, mode]);
}

export const useFit = (sku: string) => useAsync<FitAdvice>(() => api.fit(sku), [sku]);

export function useRoute(lines: CartLine[], preferred: Record<string, string> | null) {
  return useAsync<RouteResponse | null>(
    () => (lines.length ? api.route(lines, preferred) : Promise.resolve(null)),
    [JSON.stringify(lines), JSON.stringify(preferred)],
  );
}

export function useQuote(lines: CartLine[], code: string, fulfilment: string | null) {
  const mode = useStore((s) => s.mode);
  return useAsync<Quote | null>(
    () => (lines.length ? api.quote(mode, lines, code, fulfilment) : Promise.resolve(null)),
    [mode, JSON.stringify(lines), code, fulfilment],
  );
}

/** Ensure products referenced by the cart are cached (names, prices for display). */
export function useCartProducts(lines: CartLine[]) {
  const mode = useStore((s) => s.mode);
  const cache = useStore((s) => s.cacheProducts);
  return useAsync<Record<string, Product>>(async () => {
    const ps = await Promise.all(lines.map((l) => api.product(l.sku_id, mode)));
    cache(ps);
    return Object.fromEntries(ps.map((p) => [p.sku_id, p]));
  }, [mode, lines.map((l) => l.sku_id).join(",")]);
}
