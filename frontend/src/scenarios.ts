// Scenario bar (CLAUDE.md §11.4). Each scenario sets route + cart state; the current mode is kept so the
// Failing ⇄ Turnaround toggle gives the before/after pair. Expected outcomes come from the backend rules.
import type { CartLine } from "./api/client";
import type { Mode } from "./api/types";

export interface CartSetup { lines: CartLine[]; code: string; preferred: Record<string, string> }

export interface Scenario {
  id: number;
  title: string;
  summary: string;
  path: string;
  cart?: CartSetup;
  overrides?: Partial<Record<Mode, { path?: string; cart?: CartSetup }>>;
  disabled?: string;
  filters?: Record<string, string>;      // Turnaround catalog filters to apply
  assistantDraft?: string;               // question prefilled in the assistant (shopper presses Send)
}

const line = (sku_id: string): CartLine => ({ sku_id, qty: 1 });

export const SCENARIOS: Scenario[] = [
  { id: 1, title: "Fit rescue", summary: "ColdGear Mock → fit-specialist handoff", path: "/product/UA-1366072" },
  { id: 2, title: "Wide sizing", summary: "Charged Assert 10 W: half size up, Wide D", path: "/product/UA-3026179" },
  { id: 3, title: "Store rescue", summary: "Unstoppable Joggers: BOPIS at Brand House", path: "/product/UA-1388823" },
  {
    id: 4, title: "Ship-from-store", summary: "Hustle 6.0 from Factory House B", path: "/cart",
    cart: { lines: [line("UA-1384672")], code: "", preferred: { "UA-1384672": "ship_from_store" } },
  },
  { id: 5, title: "No stock anywhere", summary: "UA Tech 2.0 → DC ship", path: "/product/UA-1326413" },
  {
    id: 6, title: "Margin gate", summary: "BUNDLE10: HeatGear capped by the GM floor, Crossback at the B-tier cap, Rival (C-tier) nothing", path: "/cart",
    cart: { lines: [line("UA-1384001"), line("UA-1386424"), line("UA-1379757")], code: "BUNDLE10", preferred: {} },
    overrides: {
      // Failing half: the live site's WARMUP stacked on the 2 footwear styles Section 1.3 observed it on.
      failing: {
        cart: {
          lines: [line("UA-1384001"), line("UA-1386424"), line("UA-1379757"), line("UA-3026175"), line("UA-3027523")],
          code: "WARMUP", preferred: {},
        },
      },
    },
  },
  {
    id: 7, title: "Claim guard", summary: "Running filter excludes the Crossback; ask whether the Swacket is waterproof",
    path: "/", filters: { activity: "running" }, assistantDraft: "Is the Swacket waterproof?",
  },
  { id: 8, title: "Blocked product", summary: "OutRun: price missing", path: "/product/UA-1377043" },
];

export function resolveScenario(s: Scenario, mode: Mode) {
  const o = s.overrides?.[mode];
  return { path: o?.path ?? s.path, cart: o?.cart ?? s.cart };
}
