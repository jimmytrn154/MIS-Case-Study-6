import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { CartLine } from "../api/client";
import type { AdminStatus, ChatResponse, ImageEntry, Mode, ObservedFailures, Product, Quote, RouteResponse } from "../api/types";

/** One id per browser tab (sessionStorage), used for chat cost caps and audit grouping. */
function tabSessionId(): string {
  const key = "ua-session-id";
  let id = sessionStorage.getItem(key);
  if (!id) { id = crypto.randomUUID(); sessionStorage.setItem(key, id); }
  return id;
}

export type ChatMessage = { role: "user"; text: string } | { role: "assistant"; res: ChatResponse };

export interface Order { mode: Mode; lines: CartLine[]; quote: Quote; route: RouteResponse | null; reminder: string | null }

interface State {
  mode: Mode;
  inspector: boolean;
  annotate: boolean;
  scenarioId: number | null;
  cart: CartLine[];
  code: string;
  preferred: Record<string, string>;
  lastOrder: Order | null;
  // caches (not persisted)
  products: Record<string, Product>;
  manifest: ImageEntry[];
  observed: ObservedFailures | null;
  sessionId: string;
  catalogFilters: Record<string, string>;
  nl: { query: string; unmapped: { phrase: string; reason: string; status?: string; label?: string }[]; notice: string | null; turnId: string | null; label: string };
  assistantOpen: boolean;
  assistantDraft: string;
  chat: ChatMessage[];
  status: AdminStatus | null;
  tryon: { sku: string; colorCode: string | null } | null;     // open try-on window (never persisted)

  setMode: (m: Mode) => void;
  toggleInspector: () => void;
  toggleAnnotate: () => void;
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
  setCatalogFilters: (f: Record<string, string>) => void;
  setNl: (n: Partial<State["nl"]>) => void;
  openAssistant: (draft?: string) => void;
  closeAssistant: () => void;
  setDraft: (d: string) => void;
  pushChat: (m: ChatMessage) => void;
  setStatus: (s: AdminStatus) => void;
  openTryon: (sku: string, colorCode: string | null) => void;
  closeTryon: () => void;
}

export const useStore = create<State>()(
  persist(
    (set) => ({
      mode: "turnaround",
      inspector: false,
      annotate: false,
      scenarioId: null,
      cart: [],
      code: "",
      preferred: {},
      lastOrder: null,
      products: {},
      manifest: [],
      observed: null,
      sessionId: tabSessionId(),
      catalogFilters: {},
      nl: { query: "", unmapped: [], notice: null, turnId: null, label: "not in structured data" },
      assistantOpen: false,
      assistantDraft: "",
      chat: [],
      status: null,
      tryon: null,

      setMode: (mode) => set({ mode }),
      toggleInspector: () => set((s) => ({ inspector: !s.inspector })),
      toggleAnnotate: () => set((s) => ({ annotate: !s.annotate })),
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
      setCatalogFilters: (catalogFilters) => set({ catalogFilters }),
      setNl: (n) => set((s) => ({ nl: { ...s.nl, ...n } })),
      openAssistant: (draft) => set((s) => ({ assistantOpen: true, assistantDraft: draft ?? s.assistantDraft })),
      closeAssistant: () => set({ assistantOpen: false }),
      setDraft: (assistantDraft) => set({ assistantDraft }),
      pushChat: (m) => set((s) => ({ chat: [...s.chat, m] })),
      setStatus: (status) => set({ status }),
      openTryon: (sku, colorCode) => set({ tryon: { sku, colorCode } }),
      closeTryon: () => set({ tryon: null }),
    }),
    {
      name: "ua-turnaround",
      partialize: (s) => ({
        mode: s.mode, inspector: s.inspector, annotate: s.annotate, scenarioId: s.scenarioId, cart: s.cart, code: s.code,
        preferred: s.preferred, lastOrder: s.lastOrder,
      }),
    },
  ),
);
