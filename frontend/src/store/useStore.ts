import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { CartLine } from "../api/client";
import type { ImageEntry, Mode, ObservedFailures, Product, Quote, RouteResponse } from "../api/types";

export interface Order { mode: Mode; lines: CartLine[]; quote: Quote; route: RouteResponse | null; reminder: string | null }

interface State {
  mode: Mode;
  inspector: boolean;
  scenarioId: number | null;
  cart: CartLine[];
  code: string;
  preferred: Record<string, string>;
  lastOrder: Order | null;
  // caches (not persisted)
  products: Record<string, Product>;
  manifest: ImageEntry[];
  observed: ObservedFailures | null;

  setMode: (m: Mode) => void;
  toggleInspector: () => void;
  addToCart: (sku: string) => void;
  setQty: (sku: string, qty: number) => void;
  removeFromCart: (sku: string) => void;
  setCode: (c: string) => void;
  setPreferred: (sku: string, option: string) => void;
  loadCart: (lines: CartLine[], code: string, preferred: Record<string, string>) => void;
  setScenario: (id: number | null) => void;
  placeOrder: (o: Order) => void;
  setReminder: (r: string) => void;
  cacheProducts: (ps: Product[]) => void;
  setManifest: (m: ImageEntry[]) => void;
  setObserved: (o: ObservedFailures) => void;
}

export const useStore = create<State>()(
  persist(
    (set) => ({
      mode: "turnaround",
      inspector: false,
      scenarioId: null,
      cart: [],
      code: "",
      preferred: {},
      lastOrder: null,
      products: {},
      manifest: [],
      observed: null,

      setMode: (mode) => set({ mode }),
      toggleInspector: () => set((s) => ({ inspector: !s.inspector })),
      addToCart: (sku) =>
        set((s) => {
          const found = s.cart.find((l) => l.sku_id === sku);
          return {
            cart: found
              ? s.cart.map((l) => (l.sku_id === sku ? { ...l, qty: Math.min(l.qty + 1, 20) } : l))
              : [...s.cart, { sku_id: sku, qty: 1 }],
          };
        }),
      setQty: (sku, qty) =>
        set((s) => ({ cart: s.cart.map((l) => (l.sku_id === sku ? { ...l, qty: Math.max(1, Math.min(qty, 20)) } : l)) })),
      removeFromCart: (sku) =>
        set((s) => {
          const { [sku]: _drop, ...rest } = s.preferred;
          return { cart: s.cart.filter((l) => l.sku_id !== sku), preferred: rest };
        }),
      setCode: (code) => set({ code }),
      setPreferred: (sku, option) => set((s) => ({ preferred: { ...s.preferred, [sku]: option } })),
      loadCart: (cart, code, preferred) => set({ cart, code, preferred }),
      setScenario: (scenarioId) => set({ scenarioId }),
      placeOrder: (lastOrder) => set({ lastOrder, cart: [], code: "", preferred: {} }),
      setReminder: (r) => set((s) => (s.lastOrder ? { lastOrder: { ...s.lastOrder, reminder: r } } : {})),
      cacheProducts: (ps) => set((s) => ({ products: { ...s.products, ...Object.fromEntries(ps.map((p) => [p.sku_id, p])) } })),
      setManifest: (manifest) => set({ manifest }),
      setObserved: (observed) => set({ observed }),
    }),
    {
      name: "ua-turnaround",
      partialize: (s) => ({
        mode: s.mode, inspector: s.inspector, scenarioId: s.scenarioId, cart: s.cart, code: s.code,
        preferred: s.preferred, lastOrder: s.lastOrder,
      }),
    },
  ),
);
