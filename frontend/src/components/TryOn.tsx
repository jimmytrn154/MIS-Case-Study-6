import { useEffect, useMemo, useRef, useState } from "react";
import { api, imageUrl } from "../api/client";
import { replayTryOnColours, replayTryOnPhoto } from "../api/mockClient";
import { REPLAY } from "../api/replay";
import type { Product, TryOnConfig, TryOnEligibility, TryOnResult } from "../api/types";
import { useAsync, useFit } from "../lib/hooks";
import { FitCard } from "../modes/turnaround/Product";
import { useStore } from "../store/useStore";
import { Loading, Shimmer, Spinner } from "./Bits";
import { CompareSlider, Lightbox, ZoomImage } from "./ImageViewer";
import type { ViewerImage } from "./ImageViewer";

// AI styling preview (CLAUDE.md §7). Appearance, not fit: the caption, consent texts, limits and caps all come from
// the backend (/api/tryon/config); the fit card is always shown next to the preview. The photo is sent to the backend,
// which keeps it in memory only. In the browser it is shown only through an object URL (never localStorage, never a
// server copy), which is revoked when the photo is replaced or the window closes (bug P2).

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

function useObjectUrl(file: File | null): string | null {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!file) { setUrl(null); return; }
    const u = URL.createObjectURL(file);
    setUrl(u);
    return () => URL.revokeObjectURL(u);              // revoked on a new photo, on removal and when the window closes
  }, [file]);
  return url;
}

/** Shown while the preview is being made. Honest by design: an elapsed timer and the measured typical time from
 *  the backend; no fake percentage or stage list (the backend sends no progress events). */
function GeneratingPanel({ photoUrl, typical, slowFactor, panelRef }: {
  photoUrl: string | null; typical: number | null | undefined;
  slowFactor: number | undefined; panelRef: React.RefObject<HTMLDivElement | null>;
}) {
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    const start = Date.now();
    const t = window.setInterval(() => setElapsed(Math.floor((Date.now() - start) / 1000)), 1000);
    return () => window.clearInterval(t);
  }, []);
  const slow = !!typical && !!slowFactor && elapsed >= typical * slowFactor;
  return (
    <div ref={panelRef} tabIndex={-1} role="status" aria-live="polite" aria-busy="true" data-rule="tryon.loading"
         className="space-y-3 focus:outline-none">
      {photoUrl && (
        <div className="relative overflow-hidden rounded-lg border border-slate-200 bg-slate-100">
          <img src={photoUrl} alt="Your photo, while the preview is being created" className="block w-full opacity-60" />
          <Shimmer />
          <span className="absolute inset-0 flex items-center justify-center">
            <span className="flex items-center gap-2 rounded-full bg-white/90 px-4 py-2 text-sm font-semibold text-slate-900 shadow">
              <Spinner /> Creating your preview…
            </span>
          </span>
        </div>
      )}
      {!photoUrl && (
        <p className="flex items-center gap-2 text-sm font-semibold text-slate-900"><Spinner /> Creating your preview…</p>
      )}
      <p className="text-sm text-slate-700">
        <span aria-hidden="true">{elapsed} s</span>
        {typical ? <span> · usually about {typical} s</span> : null}
      </p>
      {slow && (
        <p className="text-xs text-slate-600">Still working: if the first result doesn't pass our checks, we try once more, which takes a little longer.</p>
      )}
      <p className="text-[11px] text-slate-500">
        Your photo isn't stored. It's sent to OpenAI only to create this preview. Closing this window stops waiting, but a
        preview that has already started may still count toward today's budget.
      </p>
    </div>
  );
}

function TryOnDialog({ sku, initialColour, product, sessionId, onClose }: {
  sku: string; initialColour: string | null; product: Product | undefined; sessionId: string; onClose: () => void;
}) {
  const cfg = useAsync<TryOnConfig>(() => api.tryonConfig(sessionId), [sessionId]);
  const elig = useAsync<TryOnEligibility>(() => api.tryonEligibility(sku, null, sessionId), [sku, sessionId]);
  const fit = useFit(sku);
  const manifest = useStore((s) => s.manifest);
  const [colour, setColour] = useState<string | null>(initialColour);
  const [consents, setConsents] = useState<Record<string, boolean>>({});
  const [file, setFile] = useState<File | null>(null);
  const photoUrl = useObjectUrl(file);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<TryOnResult | null>(null);
  const [clientError, setClientError] = useState<string | null>(null);
  const [view, setView] = useState<"preview" | "compare">("preview");
  const [lightbox, setLightbox] = useState<number | null>(null);
  const [dragging, setDragging] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const panelRef = useRef<HTMLDivElement | null>(null);
  const outcomeRef = useRef<HTMLElement | null>(null);

  // closing the window (unmount) stops waiting for a preview in flight
  useEffect(() => () => abortRef.current?.abort(), []);
  // focus: the loading panel when generation starts, the outcome (preview or refusal) when it ends
  useEffect(() => {
    if (busy) panelRef.current?.focus();
    else if (result) outcomeRef.current?.focus();
  }, [busy, result]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape" && lightbox === null) onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, lightbox]);

  const c = cfg.data;
  // replay: only colours with a reviewed, recorded preview can be "tried on" (never another colour's preview)
  const colours = REPLAY ? (elig.data?.colours_available ?? []).filter((x) => replayTryOnColours(sku).includes(x))
                         : elig.data?.colours_available ?? [];
  const replayPhoto = REPLAY ? replayTryOnPhoto(sku, colour) : null;

  async function useRecordedPhoto() {
    if (!replayPhoto) return;
    const blob = await (await fetch(replayPhoto)).blob();
    pick(new File([blob], "recorded team member photo (consented).jpg", { type: blob.type || "image/jpeg" }));
  }
  const needsColour = colours.length > 0 && colours[0] !== null;
  const allTicked = !!c && Object.keys(c.consents).every((k) => consents[k]);
  const ready = allTicked && !!file && (!needsColour || colour !== null) && !busy;
  const name = product?.identity.product_name_clean ?? sku;
  const caption = result?.caption ?? elig.data?.caption ?? c?.caption ?? null;
  const region = result?.region?.description ? result.region : elig.data?.region;

  const style = sku.replace(/^UA-/, "");
  const productEntry = manifest.filter((m) => [m.sku_id, m.sku].some((k) => k === sku || k === style))
    .find((m) => (needsColour ? m.color_code === colour : true));

  // images for the lightbox: preview (with caption) · your photo · product photo
  const images = useMemo(() => {
    const list: ViewerImage[] = [];
    if (result?.image) list.push({ src: result.image, alt: `AI styling preview of ${name}`, caption: result.caption, label: "AI styling preview" });
    if (photoUrl) list.push({ src: photoUrl, alt: "Your photo (only on this device)", label: "Your photo · shown only on this device" });
    if (productEntry) list.push({ src: imageUrl(productEntry.file), alt: `${name} product photo`, label: `${name} · product photo` });
    return list;
  }, [result, photoUrl, productEntry, name]);
  const indexOf = (label: string) => images.findIndex((i) => i.label?.startsWith(label));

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
    const ctl = new AbortController();
    abortRef.current = ctl;
    setBusy(true);
    setResult(null);
    setView("preview");
    try {
      const r = await api.tryon({ photo: file, sku_id: sku, color_code: needsColour ? colour : null, consents,
                                  session_id: sessionId, note }, ctl.signal);
      if (!ctl.signal.aborted) setResult(r);
    } catch (e) {
      if (ctl.signal.aborted) return;                  // the window was closed: nothing to show
      setResult({ ok: false, image: null, caption: c.caption, refused: { reason: "error", check: "",
        message: "The preview couldn't be created just now. Nothing was saved; please try again." } });
    } finally {
      if (!ctl.signal.aborted) setBusy(false);
      if (abortRef.current === ctl) abortRef.current = null;
    }
  }

  return (
    <div role="dialog" aria-modal="true" aria-labelledby="tryon-title"
         className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-900/50 p-4">
      <div className="mt-6 w-full max-w-5xl rounded-2xl bg-white p-5 shadow-xl">
        <header className="flex items-start justify-between gap-4">
          <div>
            <h2 id="tryon-title" className="text-lg font-bold text-slate-900">AI styling preview</h2>
            <p className="text-sm text-slate-600">{name} · shows how it looks, not how it fits.</p>
          </div>
          <button onClick={onClose} className="rounded-lg border border-slate-300 px-3 py-1 text-sm">Close</button>
        </header>
        {!c || !elig.data ? <Loading error={cfg.error ?? elig.error} /> : (
          <div className="mt-4 grid gap-5 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            <div className="space-y-4">
              {region?.description && (
                <p data-rule="tryon.region" className="rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-700">
                  <span className="font-semibold">Only this part of your photo can change:</span> {region.description}.
                  {" "}Everything else is kept exactly as in your photo.
                </p>
              )}
              {busy ? (
                <GeneratingPanel photoUrl={photoUrl} typical={c.typical_seconds}
                                 slowFactor={c.slow_after_factor} panelRef={panelRef} />
              ) : result?.image ? (
                <figure ref={outcomeRef} tabIndex={-1}
                        className="tryon-fade-in focus:outline-none" data-rule="tryon.watermark" data-inspect={JSON.stringify({ turn_id: result.turn_id, cost_usd: result.cost_usd, quality: result.quality, watermarked: result.watermarked, region: result.region, checks: result.checks })}>
                  <div role="tablist" aria-label="Preview view" className="mb-2 flex gap-1 text-xs">
                    {(["preview", "compare"] as const).map((v) => (
                      <button key={v} role="tab" aria-selected={view === v} onClick={() => setView(v)} disabled={v === "compare" && !photoUrl}
                              className={`rounded-full border px-3 py-1 ${view === v ? "border-slate-900 bg-slate-900 text-white" : "border-slate-300 bg-white"} disabled:opacity-40`}>
                        {v === "preview" ? "Preview" : "Compare with your photo"}
                      </button>
                    ))}
                  </div>
                  {view === "compare" && photoUrl ? (
                    <CompareSlider before={{ src: photoUrl, alt: "Your photo", label: "Your photo" }}
                                   after={{ src: result.image, alt: `AI styling preview of ${name}`, label: "Preview" }}
                                   caption={result.caption} />
                  ) : (
                    <>
                      <ZoomImage image={images[0]} onOpen={() => setLightbox(0)} panel="inside"
                                 imgClassName="rounded-lg border border-slate-200" />
                      <figcaption className="mt-1 text-xs font-semibold text-slate-700">{result.caption}</figcaption>
                      <p className="text-[11px] text-slate-500">Hover to zoom · click for full size</p>
                    </>
                  )}
                  <p className="mt-1 text-[11px] text-slate-500">Your photo was not stored. Previews left this session: {result.caps?.previews_left}.</p>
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
                    <p id="tryon-photo-label" className={`text-sm font-semibold ${allTicked ? "text-slate-900" : "text-slate-400"}`}>Your photo</p>
                    <input ref={fileInput} type="file" accept="image/jpeg,image/png" disabled={!allTicked} tabIndex={-1}
                           aria-hidden="true" className="sr-only"
                           onChange={(e) => { pick(e.target.files?.[0] ?? null); e.target.value = ""; }} />
                    <div data-rule="tryon.upload" aria-labelledby="tryon-photo-label"
                         onDragOver={(e) => { if (allTicked) { e.preventDefault(); setDragging(true); } }}
                         onDragLeave={() => setDragging(false)}
                         onDrop={(e) => { e.preventDefault(); setDragging(false); if (allTicked && !REPLAY) pick(e.dataTransfer.files?.[0] ?? null); }}
                         className={`mt-1 flex items-center gap-3 rounded-lg border-2 border-dashed p-3 ${!allTicked ? "border-slate-200 bg-slate-50" : dragging ? "border-sky-500 bg-sky-50" : "border-slate-300 bg-white"}`}>
                      {photoUrl ? (
                        <>
                          <img src={photoUrl} alt="Your photo (only on this device)" className="h-20 w-16 rounded object-cover" />
                          <div className="min-w-0 flex-1">
                            <p className="truncate text-sm text-slate-800" title={file?.name}>{file?.name}</p>
                            <div className="mt-1 flex gap-2">
                              {!REPLAY && (
                                <button type="button" onClick={() => fileInput.current?.click()} disabled={!allTicked}
                                        className="rounded-lg border border-slate-300 px-3 py-1 text-xs font-semibold text-slate-900 hover:bg-slate-50 disabled:cursor-not-allowed disabled:text-slate-400">
                                  Change photo
                                </button>
                              )}
                              <button type="button" onClick={() => pick(null)}
                                      className="rounded-lg border border-slate-300 px-3 py-1 text-xs font-semibold text-slate-900 hover:bg-slate-50">
                                Remove
                              </button>
                            </div>
                          </div>
                        </>
                      ) : (
                        <>
                          {REPLAY ? (
                            <>
                              <button type="button" onClick={useRecordedPhoto} disabled={!allTicked || !replayPhoto}
                                      data-rule="replay.tryon_photo"
                                      className="rounded-lg bg-indigo-700 px-4 py-2 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:bg-slate-300">
                                Use the recorded photo
                              </button>
                              <span className={`text-xs ${allTicked ? "text-slate-600" : "text-slate-400"}`}>
                                {!replayPhoto ? "No reviewed preview was recorded for this product in replay"
                                  : allTicked ? "Replay: a consenting team member's photo; nothing is uploaded" : "Tick all three boxes first"}
                              </span>
                            </>
                          ) : (
                            <>
                              <button type="button" onClick={() => fileInput.current?.click()} disabled={!allTicked}
                                      className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-semibold text-white hover:bg-slate-700 disabled:cursor-not-allowed disabled:bg-slate-300">
                                Choose a photo
                              </button>
                              <span className={`text-xs ${allTicked ? "text-slate-600" : "text-slate-400"}`}>
                                {allTicked ? "or drag it here" : "Tick all three boxes first"}
                              </span>
                            </>
                          )}
                        </>
                      )}
                    </div>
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
                <p ref={(el) => { outcomeRef.current = el; }} tabIndex={-1} role="alert" data-rule={result?.refused?.check || "tryon.client"}
                   className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-950">
                  {clientError ?? result?.refused?.message}
                </p>
              )}
              {result && (
                <div className="flex flex-wrap gap-3 text-xs">
                  <button onClick={() => { setResult(null); setClientError(null); }} className="text-sky-700 underline">
                    {result.image ? "Make another preview" : "Try again"}
                  </button>
                  {file && (
                    <button onClick={() => { pick(null); if (fileInput.current) fileInput.current.value = ""; }}
                            className="text-sky-700 underline">Remove my photo</button>
                  )}
                </div>
              )}
              {!busy && (photoUrl || productEntry) && (
                <div className="grid grid-cols-2 gap-3">
                  {photoUrl && result && (
                    <div>
                      <p className="mb-1 text-[11px] font-semibold text-slate-600">Your photo · only on this device</p>
                      <ZoomImage image={images[indexOf("Your photo")]} onOpen={() => setLightbox(indexOf("Your photo"))}
                                 panel="inside" imgClassName="max-h-56 rounded-lg border border-slate-200 object-contain" />
                    </div>
                  )}
                  {productEntry && (
                    <div>
                      <p className="mb-1 text-[11px] font-semibold text-slate-600">Product photo</p>
                      <ZoomImage image={images[indexOf(name)]} onOpen={() => setLightbox(indexOf(name))}
                                 panel="inside" imgClassName="max-h-56 rounded-lg border border-slate-200 bg-slate-50 object-contain" />
                    </div>
                  )}
                </div>
              )}
            </div>
            <aside aria-label="Fit advice" className="space-y-2">
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">For fit and size, use this, not the preview</p>
              {result?.fit_advice ? <FitCard f={result.fit_advice} sku={sku} /> : fit.data ? <FitCard f={fit.data} sku={sku} /> : <Loading error={fit.error} />}
              {caption && !result?.image && <p className="text-[11px] text-slate-500">Every preview carries: “{caption}”.</p>}
            </aside>
          </div>
        )}
      </div>
      {lightbox !== null && images[lightbox] && (
        <Lightbox images={images} index={lightbox} onClose={() => setLightbox(null)} />
      )}
    </div>
  );
}
