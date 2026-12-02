// Shapes returned by the backend. The backend is the source of truth for every number.
export type Mode = "failing" | "turnaround";

export interface Source { doc: string; quote: string }
export interface Colour { code: string; name: string | null }
export interface FAQ { q: string; a: string; source_field: string }
export interface DerivedEntry {
  kind: "added" | "changed"; old: unknown; new: unknown; reason: string; by: string;
  pending_confirmation?: boolean; simulated?: boolean;
}

export interface StoreRow {
  store_id: string; label: string; type: string; units: number; simulated: true;
  status?: "available" | "limited" | "none"; message?: string;
}

export interface Friction {
  id: string; friction_point: string; severity: string; observed: string;
  render: Record<string, unknown>; sources: Source[]; pending_confirmation: boolean;
  note?: string | null; todo?: string | null;
}

export interface FailingRender {
  out_of_stock_all_colours?: boolean; no_stock_signal?: boolean;
  price_blank?: boolean; add_to_cart_enabled?: boolean;
  fit_copy?: string[]; indexed_copy_fit?: string; fit_field?: string;
  qa_only?: { pim_field: string; value: unknown }[];
  colours_behind_show_more?: boolean; unnamed_codes_raw?: boolean; hidden_colour_count?: number;
  legacy_warmup?: boolean; sale_tag_no_price?: boolean; has_duplicate_card?: string;
}

export interface Product {
  sku_id: string; style_id: string; source_url: string;
  identity: { product_name_clean: string; gender: string; department: string; category: string; subcategory: string };
  pricing: { list_price_usd: number | null; current_price_usd: number | null; markdown_pct: number | null; price_status: string };
  margin: { margin_tier: string; modeled_gm_at_current_price_pct: number | null; stacked_code: boolean; sale_tag_no_price: boolean };
  materials: { composition_text: string; recycled_claim_status: string };
  performance: { technologies: string[]; climate: string; water_protection: string; activities: string[]; support_level: string };
  variants: { colors: Colour[]; color_count_rendered: number; color_list_complete: boolean | null };
  fit_sizing: {
    fit_class: string; fit_conflict: boolean; size_advice: string; size_risk_score: number; fit_confidence: number;
    return_risk_tier: string; return_risk_drivers: string[]; length_options: string[]; width_options: string[];
  };
  omnichannel: { bopis_candidate: boolean; ship_from_store_candidate: boolean; split_shipment_risk: string };
  social_proof: { rating: number | null; review_count: number | null; recommend_pct: number | null; quality_flag: string };
  governance: { verified_claims: string[]; prohibited_claims: string[]; human_review_status: string; data_quality_issues: string[] };
  seo: { faq: FAQ[]; seo_title?: string; meta_description?: string };
  bundle_role: "anchor" | "add_on";
  price: number | null;
  purchasable: boolean;
  stock: { simulated: true; label: string; stores: StoreRow[] };
  derived: Record<string, DerivedEntry>;
  // mode-specific extras
  failing?: {
    render: FailingRender; frictions: Friction[]; observed_on: string; source_doc: string;
    content: {
      feature_bullets: { pim_field: string; value: string }[];
      composition: { pim_field: string; value: string } | null;
      qa: { pim_field: string; q: null; a: string }[];
      qa_only_fields: string[];
    };
  };
  offer?: { tier: string; status: string; bundle10_max_pct: number; rule: string; label: string };
  colours_not_published?: { count: number; sources: Source[] } | null;
}

export interface DuplicateCard {
  card_id: string; style_id: string; name: string; price: null; duplicate_of: string; label: string;
  friction_id: string; sources: Source[];
}

export interface CatalogResponse {
  mode: Mode; items: Product[];
  duplicate_cards?: DuplicateCard[];
  catalog_notes?: { id: string; friction_id: string; text: string; sources: Source[] }[];
  facets?: Record<string, string[]>;
  filters_applied?: Record<string, string | number>;
}

export interface FitAdvice {
  sku_id: string; fit_class: string; fit_conflict: boolean; size_advice: string; size_risk_score: number;
  fit_confidence: number; return_risk_tier: string; drivers: string[]; handoff: boolean;
  handoff_queue: string | null; message: string; size_list_note: string;
  length_options: string[]; width_options: string[];
}

export interface RouteOption { type: string; stores?: StoreRow[]; simulated?: boolean; note?: string; reason?: string }
export interface RouteLine {
  sku_id: string; qty: number; purchasable: boolean; split_shipment_risk: string;
  store_stock: StoreRow[]; options: RouteOption[]; offered: string[]; selected: string;
  selection: "auto" | "preferred"; selected_store: StoreRow | null; notes: string[]; simulated: true;
}
export interface RouteResponse {
  lines: RouteLine[]; consolidation: { applied: boolean; store_id: string | null; skus: string[]; reason?: string };
  simulated: true; stock_label: string; note: string;
}

export interface LineDiscount {
  sku_id: string; qty: number; status: "ok" | "blocked"; unit_price: number | null; discount: number;
  discount_pct: number; unit_discount_usd: number; line_total_usd: number | null; reason: string;
}
export interface GmCheck {
  sku_id: string; tier: string; gm_current: number; discount: number; gm_after: number; gm_floor: number;
  ok: boolean; below_floor_at_current_price: boolean; label: string;
}
export interface Totals { subtotal_usd: number; discount_usd: number; total_usd: number; currency: string }
export interface TurnaroundQuote {
  mode: "turnaround"; valid: boolean; code: string | string[] | null; reason: string; escalate: string | null;
  line_discounts: LineDiscount[]; shipping: string; points: number; points_status: string | null;
  gm_check: GmCheck[]; totals: Totals & { excludes_blocked_lines: boolean }; label: string;
}
export interface LegacyLeak {
  sku_id: string; gm_current: number; extra_pct: number; gm_after: number; gm_floor: number; below_floor: boolean;
  list_price: number; sale_price: number; final_unit_price: number; label: string; friction_id: string;
}
export interface FailingQuote {
  mode: "failing"; code: string | null; status: string;
  lines: { sku_id: string; qty: number; unit_price: number | null; extra_pct: number; unit_discount_usd: number; line_total_usd: number | null; price_label?: string }[];
  totals: { subtotal_usd: number | null; discount_usd: number; total_usd: number | null; currency: string; has_blank_price_lines: boolean };
  legacy_leak: LegacyLeak[]; shipping: string;
}
export type Quote = TurnaroundQuote | FailingQuote;

// CLAUDE.md §2 says `sku`; the team's manifest uses `sku_id`. Both are accepted.
export interface ImageEntry { sku?: string; sku_id?: string; color_code: string | null; file: string; source_url: string; retrieved_on: string; use?: string[] }

export interface ObservedFailures {
  frictions: (Omit<Friction, "render" | "pending_confirmation"> & { skus: { sku_id: string; sources: Source[] }[] })[];
}

// --- M3: assistant, audit, admin ---------------------------------------------
export type Queue = "fit_specialist" | "merchandising" | "customer_service";
export interface AgentOutput {
  answer: string; cited_fields: { sku_id: string; field: string }[]; skus: string[]; confidence: number;
  escalate: { queue: Queue; reason: string } | null;
}
export interface GuardVerdict { check: string; verdict: "pass" | "block" | "fix"; detail: string; stage?: string; attempt?: number }
export interface Caps {
  session_spend_usd: number; session_cap_usd: number; daily_spend_usd: number; daily_cap_usd: number;
  override: boolean; status: string; session_hit: boolean; daily_hit: boolean;
}
export interface ChatResponse {
  turn_id: string; output: AgentOutput; guards: GuardVerdict[]; any_block: boolean; retried: boolean;
  ticket: { ticket_id: string; queue: Queue } | null; cost_usd: number; caps: Caps; killswitch: boolean;
  ui_action?: { type: "open_tryon"; sku_id: string; color_code: string | null } | null;
}
export interface AdminStatus {
  killswitch: boolean; caps: Caps; chat_model: string; moderation_model: string; pricing_source: string;
  assistant_available: boolean; nl_search_model: string; image_model: string; tryon_caps: TryOnCaps;
  spend_split: { today: SpendSplit; session?: SpendSplit };
}
export interface AuditEvent {
  id: number; ts: string; turn_id: string; session_id: string; mode: string; kind: string;
  payload: Record<string, unknown>; cost_usd: number; latency_ms: number;
}
export interface TurnSummary {
  turn_id: string; ts: string; session_id: string; cost_usd: number; model_calls: number; tool_calls: number;
  model_latency_ms: number; user_msg: string | null; kind?: "chat" | "tryon" | "nl_search"; final: { output: AgentOutput; original_text: string | null } | null;
}
export interface AuditSummary {
  turns: TurnSummary[];
  cost: { turns: number; mean_usd: number | null; median_usd: number | null; min_usd: number | null; max_usd: number | null; total_usd: number };
  nl_cost: { queries: number; mean_usd: number | null; median_usd: number | null; total_usd: number };
  tryon_cost: { prompt_version: string; all: CostStats; by_quality: Record<string, CostStats> };
  tickets: { ticket_id: string; ts: string; queue: Queue; reason: string; sku_id: string | null; source: string }[];
}

// --- M6: NL search ---------------------------------------------------------------
export interface NLFilter { field: string; value: string; query_phrase: string }
export interface NLResult {
  turn_id: string; query: string; filters: NLFilter[]; max_price: { value: number; query_phrase: string } | null;
  unmapped: { phrase: string; reason: string; status?: string; label?: string; field?: string | null }[]; results: { sku_id: string; name: string; price: number | null }[];
  fallback: "keyword" | "blocked" | null; notice: string | null; cost_usd: number; unmapped_label: string;
}
export interface SpendSplit { chat_usd: number; nl_search_usd: number; tryon_usd: number }

// --- M5: try-on ("AI styling preview") ------------------------------------------------
export interface CostStats { previews: number; mean_usd: number | null; median_usd: number | null; total_usd: number; mean_latency_ms?: number }
export interface TryOnCaps {
  session_used: number; session_max: number; previews_left: number; daily_spend_usd: number; daily_cap_usd: number;
  daily_count: number; session_hit: boolean; daily_hit: boolean;
}
export interface TryOnConfig {
  caption: string; consents: Record<string, string>; allowed_skus: string[]; excluded: Record<string, string>;
  max_upload_mb: number; formats: string[]; max_long_edge_px: number; model: string; quality: string; caps: TryOnCaps;
  /** median seconds of measured successful previews (null until enough measurements) */
  typical_seconds?: number | null; slow_after_factor?: number;
}
export interface TryOnEligibility {
  sku_id: string; color_code: string | null; eligible: boolean; reason: string | null; message: string | null;
  detail: string; colours_available: (string | null)[]; caption: string; caps: TryOnCaps;
  region?: TryOnRegion | null;
}
export interface TryOnRegion { kind: string | null; description?: string | null; locator?: string | null;
  edit_area_pct?: number; mask_hint?: boolean; people?: number }
export interface TryOnAttempt { attempt: number; drift: number; alignment: number; region_changed: number;
  alignment_ok: boolean; region_changed_ok: boolean; outside_identical: boolean; cost_usd: number }
export interface TryOnResult {
  turn_id?: string; ok: boolean; refused: { reason: string; message: string; check: string } | null;
  image: string | null; caption: string; watermarked?: boolean; fit_advice?: FitAdvice | null;
  product?: { sku_id: string; name: string | null; color_code: string | null }; cost_usd?: number;
  quality?: string; caps?: TryOnCaps; guards?: GuardVerdict[];
  region?: TryOnRegion | null; checks?: { attempts: number; per_attempt: TryOnAttempt[]; mask_hint: boolean };
}
