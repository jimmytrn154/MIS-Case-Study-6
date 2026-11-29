import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { Product, TryOnConfig, TryOnEligibility, TryOnResult } from "../api/types";
import { useAsync, useFit } from "../lib/hooks";
import { FitCard } from "../modes/turnaround/Product";
import { useStore } from "../store/useStore";
import { Loading } from "./Bits";

// AI styling preview (CLAUDE.md §7). Appearance, not fit: the caption, consent texts, limits and caps all come from
// the backend (/api/tryon/config); the fit card is always shown next to the preview. The photo is sent once to the
// backend, which keeps it in memory only; the browser drops its reference after the request.

function colourName(p: Product | undefined, code: string | null) {
  if (code === null) return "No colour list published";
  const c = p?.variants.colors.find((x) => x.code === code);
  return c ? `${c.code} ${c.name ?? "name not published"}` : code;
}

/** Product-page entry point: enabled only when the backend says this product can be tried on. */
export function TryOnButton({ p }: { p: Product }) {
  const { sessionId, openTryon, status } = useStore();
  const elig = useAsync<TryOnEligibility>(() => api.tryonEligibility(p.sku_id, null, sessionId),
                                          [p.sku_id, sessionId, status?.killswitch, status?.tryon_caps?.session_used]);
  if (!elig.data) return null;
  const e = elig.data;
  return (
    <div data-rule="tryon.eligibility" data-inspect={JSON.stringify(e)}>
      <button
        disabled={!e.eligible}
        onClick={() => openTryon(p.sku_id, e.colours_available.length === 1 ? e.colours_available[0] : null)}
        className="w-full rounded-lg border border-slate-300 bg-white py-2 text-sm font-semibold text-slate-900 hover:bg-slate-50 disabled:cursor-not-allowed disabled:text-slate-400"
      >
        Try it on · AI styling preview
      </button>
      <p className="mt-1 text-[11px] text-slate-500">
        {e.eligible ? `${e.caption}. Previews left this session: ${e.caps.previews_left}.` : e.message}
      </p>
    </div>
  );
}

export function TryOnModal() {
  const { tryon, closeTryon, sessionId, products, mode, setStatus } = useStore();
  if (!tryon || mode !== "turnaround") return null;
  return <TryOnDialog key={tryon.sku} sku={tryon.sku} initialColour={tryon.colorCode} product={products[tryon.sku]}
                      sessionId={sessionId} onClose={() => { closeTryon(); api.status(sessionId).then(setStatus).catch(() => undefined); }} />;
}

function TryOnDialog({ sku, initialColour, product, sessionId, onClose }: {
  sku: string; initialColour: string | null; product: Product | undefined; sessionId: string; onClose: () => void;
}) {
  const cfg = useAsync<TryOnConfig>(() => api.tryonConfig(sessionId), [sessionId]);
  const elig = useAsync<TryOnEligibility>(() => api.tryonEligibility(sku, null, sessionId), [sku, sessionId]);
  const fit = useFit(sku);
  const [colour, setColour] = useState<string | null>(initialColour);
  const [consents, setConsents] = useState<Record<string, boolean>>({});
  const [file, setFile] = useState<File | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<TryOnResult | null>(null);
  const [clientError, setClientError] = useState<string | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const c = cfg.data;
  const colours = elig.data?.colours_available ?? [];
  const needsColour = colours.length > 0 && colours[0] !== null;
  const allTicked = !!c && Object.keys(c.consents).every((k) => consents[k]);
  const ready = allTicked && !!file && (!needsColour || colour !== null) && !busy;

  function pick(f: File | null) {
    setClientError(null);
    setResult(null);
    if (f && c && f.size > c.max_upload_mb * 1024 * 1024) {
      setClientError(`That photo is larger than ${c.max_upload_mb} MB.`);
      f = null;
    }
    setFile(f);
  }

  async function submit() {
    if (!file || !c) return;
    setBusy(true);
    setResult(null);
    try {
      const r = await api.tryon({ photo: file, sku_id: sku, color_code: needsColour ? colour : null, consents,
                                  session_id: sessionId, note });
      setResult(r);
    } catch (e) {
      setResult({ ok: false, image: null, caption: c.caption, refused: { reason: "error", check: "",
        message: "The preview couldn't be created just now. Nothing was saved; please try again." } });
    } finally {
      setBusy(false);
      setFile(null);                                   // drop the browser's reference to the photo
      if (fileInput.current) fileInput.current.value = "";
    }
  }

  return (
    <div role="dialog" aria-modal="true" aria-labelledby="tryon-title"
         className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-900/50 p-4">
      <div className="mt-6 w-full max-w-4xl rounded-2xl bg-white p-5 shadow-xl">
        <header className="flex items-start justify-between gap-4">
          <div>
            <h2 id="tryon-title" className="text-lg font-bold text-slate-900">AI styling preview</h2>
            <p className="text-sm text-slate-600">{product?.identity.product_name_clean ?? sku} · shows how it looks, not how it fits.</p>
          </div>
          <button onClick={onClose} className="rounded-lg border border-slate-300 px-3 py-1 text-sm">Close</button>
        </header>
        {!c || !elig.data ? <Loading error={cfg.error ?? elig.error} /> : (
          <div className="mt-4 grid gap-5 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            <div className="space-y-4">
              {result?.image ? (
                <figure data-rule="tryon.watermark" data-inspect={JSON.stringify({ turn_id: result.turn_id, cost_usd: result.cost_usd, quality: result.quality, watermarked: result.watermarked })}>
                  <img src={result.image} alt={`AI styling preview of ${product?.identity.product_name_clean ?? sku}`}
                       className="w-full rounded-lg border border-slate-200" />
                  <figcaption className="mt-1 text-xs font-semibold text-slate-700">{result.caption}</figcaption>
                  <p className="text-[11px] text-slate-500">Your photo was not stored. Previews left this session: {result.caps?.previews_left}.</p>
                </figure>
              ) : (
                <>
                  {needsColour && (
                    <fieldset>
                      <legend className="text-sm font-semibold text-slate-900">Colour</legend>
                      <div className="mt-1 flex flex-wrap gap-1.5">
                        {(product?.variants.colors ?? []).map((pc) => {
                          const available = colours.includes(pc.code);
                          return (
                            <button key={pc.code} disabled={!available} onClick={() => setColour(pc.code)}
                                    title={available ? "" : "Preview unavailable for this colour"}
                                    className={`rounded border px-2 py-0.5 text-xs ${colour === pc.code ? "border-slate-900 bg-slate-900 text-white" : "border-slate-200 bg-white"} disabled:cursor-not-allowed disabled:text-slate-300`}>
                              {colourName(product, pc.code)}
                            </button>
                          );
                        })}
                      </div>
                      {colour === null && <p className="mt-1 text-[11px] text-slate-500">Choose a colour. Greyed-out colours: preview unavailable for this colour.</p>}
                    </fieldset>
                  )}
                  <fieldset className="space-y-1.5 rounded-lg border border-slate-200 p-3" aria-label="Consent">
                    <legend className="px-1 text-sm font-semibold text-slate-900">Before you upload</legend>
                    {Object.entries(c.consents).map(([k, label]) => (
                      <label key={k} className="flex items-start gap-2 text-sm text-slate-800">
                        <input type="checkbox" className="mt-0.5" checked={!!consents[k]}
                               onChange={(e) => setConsents({ ...consents, [k]: e.target.checked })} />
                        <span>{label}</span>
                      </label>
                    ))}
                  </fieldset>
                  <div>
                    <label className={`block text-sm font-semibold ${allTicked ? "text-slate-900" : "text-slate-400"}`}>
                      Your photo
                      <input ref={fileInput} type="file" accept="image/jpeg,image/png" disabled={!allTicked}
                             onChange={(e) => pick(e.target.files?.[0] ?? null)}
                             className="mt-1 block w-full text-sm font-normal disabled:cursor-not-allowed" />
                    </label>
                    <p className="mt-0.5 text-[11px] text-slate-500">
                      {c.formats.map((f) => f.toUpperCase()).join(" or ")}, up to {c.max_upload_mb} MB. Location and camera data are removed before processing.
                      {!allTicked && " Tick all three boxes to enable the upload."}
                    </p>
                  </div>
                  <label className="block text-sm font-semibold text-slate-900">
                    Request (optional)
                    <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={200}
                           placeholder="e.g. show me in this colour"
                           className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1 text-sm font-normal" />
                  </label>
                  <p className="text-[11px] text-slate-500">The preview always keeps your body, pose and face as they are in your photo.</p>
                  <button onClick={submit} disabled={!ready}
                          className="w-full rounded-lg bg-slate-900 py-2.5 font-semibold text-white disabled:bg-slate-300">
                    {busy ? "Creating preview…" : "Create preview"}
                  </button>
                </>
              )}
              {(clientError || result?.refused) && (
                <p role="alert" data-rule={result?.refused?.check || "tryon.client"}
                   className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-950">
                  {clientError ?? result?.refused?.message}
                </p>
              )}
              {result && (
                <button onClick={() => { setResult(null); setClientError(null); }} className="text-xs text-sky-700 underline">
                  {result.image ? "Make another preview" : "Try again"}
                </button>
              )}
            </div>
            <aside aria-label="Fit advice" className="space-y-2">
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">For fit and size, use this, not the preview</p>
              {result?.fit_advice ? <FitCard f={result.fit_advice} sku={sku} /> : fit.data ? <FitCard f={fit.data} sku={sku} /> : <Loading error={fit.error} />}
            </aside>
          </div>
        )}
      </div>
    </div>
  );
}
