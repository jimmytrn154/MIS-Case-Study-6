// Mock transport for the offline replay build (CLAUDE.md §13). Same interface as the live client: every call is
// answered from replay/fixtures/api.json (recorded by `npm run record` against the live backend). Rules, prices,
// stock and AI answers are never recomputed here; a request that was not recorded raises ReplayMiss.
//
// Private assets (product photos, reviewed try-on previews) come from the build-time module
// "virtual:replay-private" (vite.config.ts). They are never in git: the README says the replay file is for private
// submission only.
import { ReplayMiss, replayKey, tryOnRefusalKey } from "./replay";
import type { TryOnResult } from "./types";

export interface ReplayFixtures {
  recorded_at: string;
  backend: { tryon_session_max: number; committed_session_max: number };
  exchanges: Record<string, { status: number; body: unknown }>;
  chat_prompts: Record<string, string[]>;                       // context sku ("" = no product) → recorded questions
  nl_queries: string[];
}

export interface ReplayTryOn {
  sku_id: string; color_code: string | null; image: string; source_photo: string | null;
  result: Omit<TryOnResult, "image" | "caps"> & Record<string, unknown>;
  human_review: { reviewer: string; reviewed_at: string; confirmed: string[] };
}

export interface ReplayPrivate {
  images: Record<string, string>;                                // manifest file name → data URL (downscaled)
  tryon: ReplayTryOn[];
}

let FX: ReplayFixtures | null = null;
let PRIV: ReplayPrivate = { images: {}, tryon: [] };
let previewsUsed = 0;

/** Load fixtures and private assets before the first render (main.tsx). */
export async function loadReplay(): Promise<void> {
  const fx = import.meta.glob<ReplayFixtures>("../../replay/fixtures/api.json", { import: "default" });
  const load = Object.values(fx)[0];
  FX = load ? await load() : { recorded_at: "", backend: { tryon_session_max: 0, committed_session_max: 0 },
                               exchanges: {}, chat_prompts: {}, nl_queries: [] };
  const priv = await import("virtual:replay-private");
  PRIV = priv.default as ReplayPrivate;
}

export const replayInfo = () => ({ recordedAt: FX?.recorded_at ?? "", fixtures: Object.keys(FX?.exchanges ?? {}).length,
                                   tryonPreviews: PRIV.tryon.length, images: Object.keys(PRIV.images).length });
export const replayChatPrompts = (sku: string | null) => FX?.chat_prompts[sku ?? ""] ?? [];
export const replayNlQueries = () => FX?.nl_queries ?? [];
export const replayImageUrl = (file: string) => PRIV.images[file] ?? null;
export const replayTryOnPhoto = (sku: string, colour: string | null) =>
  PRIV.tryon.find((t) => t.sku_id === sku && t.color_code === colour)?.source_photo
  ?? PRIV.tryon.find((t) => t.sku_id === sku)?.source_photo ?? null;
export const replayTryOnColours = (sku: string) => PRIV.tryon.filter((t) => t.sku_id === sku).map((t) => t.color_code);

function capped(): boolean {
  const max = FX?.backend.tryon_session_max ?? 0;
  return max > 0 && previewsUsed >= max;
}

function lookup<T>(key: string): T {
  const hit = FX?.exchanges[key];
  if (!hit) throw new ReplayMiss(key);
  if (hit.status >= 400 && hit.status !== 400 && hit.status !== 413) throw new Error(`${key} → HTTP ${hit.status} (recorded)`);
  return withReplayCaps(structuredClone(hit.body)) as T;
}

/** Recorded try-on caps describe a fresh session; replay shows this replay session's own count instead (the cap
 *  itself is the recorded backend value, never a number written here). */
function withReplayCaps(body: unknown): unknown {
  const fix = (caps: Record<string, unknown> | undefined) => {
    if (!caps || typeof caps.session_max !== "number") return;
    caps.session_used = previewsUsed;
    caps.previews_left = Math.max(0, caps.session_max - previewsUsed);
    caps.session_hit = previewsUsed >= caps.session_max;
  };
  if (body && typeof body === "object") {
    const b = body as Record<string, Record<string, unknown> | undefined>;
    fix(b.caps);
    fix(b.tryon_caps);
  }
  return body;
}

export async function mockTransport<T>(path: string, init?: RequestInit): Promise<T> {
  const method = init?.method ?? "GET";
  const key = replayKey(method, path, init?.body ?? null);
  // the over-budget state was recorded separately ("capped"): used once this replay session reaches the cap
  if (capped() && (path.startsWith("/api/tryon/") || path.startsWith("/api/admin/status"))) {
    const cappedKey = replayKey(method, path, init?.body ?? null, "capped");
    if (FX?.exchanges[cappedKey]) return lookup<T>(cappedKey);
  }
  return lookup<T>(key);
}

/** Replay try-on: returns the reviewed, recorded preview for this product (no upload, no model call). */
export async function mockTryOn(form: { sku_id: string; color_code: string | null; note: string }): Promise<TryOnResult> {
  const max = FX?.backend.tryon_session_max ?? 0;
  const caps = (left: number) => ({ session_used: previewsUsed, session_max: max, previews_left: left,
                                    session_hit: left <= 0 }) as unknown as TryOnResult["caps"];
  // a refusal recorded for this request note (e.g. "make me slimmer": refused before any model call)
  const refused = FX?.exchanges[tryOnRefusalKey(form.sku_id, form.note)];
  if (refused) return { ...(structuredClone(refused.body) as TryOnResult), caps: caps(Math.max(0, max - previewsUsed)) };
  const rec = PRIV.tryon.find((t) => t.sku_id === form.sku_id && t.color_code === form.color_code)
    ?? PRIV.tryon.find((t) => t.sku_id === form.sku_id);
  if (!rec) throw new ReplayMiss(`POST /api/tryon ${form.sku_id}`);
  previewsUsed += 1;
  return { ...(rec.result as unknown as TryOnResult), image: rec.image, caps: caps(Math.max(0, max - previewsUsed)) };
}
