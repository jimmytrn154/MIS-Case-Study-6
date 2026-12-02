import { useCallback, useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";

// Image viewing like a modern storefront (bug P2): click to open a full-resolution lightbox, hover to magnify the
// area under the cursor in a side panel, and a before/after compare slider. Works on any src, including a browser
// object URL for the shopper's own photo (never uploaded anywhere by this component). For an AI preview, `caption`
// is always shown in the zoom panel and the lightbox, on top of the watermark already burned into the pixels.

export interface ViewerImage { src: string; alt: string; caption?: string | null; label?: string }

const ZOOM = 2.5;
const ZOOM_PCT = ZOOM * 100;

function canHover() {
  return typeof window !== "undefined" && window.matchMedia?.("(hover: hover) and (pointer: fine)").matches;
}

/** An image that magnifies on hover (side panel) and opens the lightbox on click or Enter. */
export function ZoomImage({ image, onOpen, className = "", imgClassName = "", panel = "right", children }: {
  image: ViewerImage; onOpen: () => void; className?: string; imgClassName?: string;
  panel?: "right" | "inside"; children?: ReactNode;
}) {
  const wrap = useRef<HTMLButtonElement>(null);
  const [pos, setPos] = useState<{ x: number; y: number } | null>(null);
  const [natural, setNatural] = useState<{ w: number; h: number } | null>(null);
  const hover = canHover();

  function move(e: React.MouseEvent) {
    if (!hover || !wrap.current) return;
    const r = wrap.current.getBoundingClientRect();
    setPos({ x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)),
             y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)) });
  }

  const lens = 1 / ZOOM;
  return (
    <div className={`relative ${className}`}>
      <button ref={wrap} type="button" onClick={onOpen} onMouseMove={move} onMouseLeave={() => setPos(null)}
              aria-label={`Open full-size image: ${image.alt}`}
              className="group relative block w-full cursor-zoom-in overflow-hidden rounded-lg focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-500">
        <img src={image.src} alt={image.alt} draggable={false}
             onLoad={(e) => setNatural({ w: e.currentTarget.naturalWidth, h: e.currentTarget.naturalHeight })}
             className={`block w-full select-none ${imgClassName}`} />
        {pos && (
          <span aria-hidden="true" className="pointer-events-none absolute border-2 border-white/90 bg-white/20 shadow"
                style={{ width: `${lens * 100}%`, height: `${lens * 100}%`,
                         left: `${Math.min(1 - lens, Math.max(0, pos.x - lens / 2)) * 100}%`,
                         top: `${Math.min(1 - lens, Math.max(0, pos.y - lens / 2)) * 100}%` }} />
        )}
        {children}
      </button>
      {pos && natural && (
        <div aria-hidden="true"
             className={`pointer-events-none absolute z-40 overflow-hidden rounded-lg border border-slate-300 bg-white shadow-xl ${panel === "right" ? "left-full top-0 ml-3 hidden h-full w-full md:block" : "inset-0"}`}
             style={{ backgroundImage: `url("${image.src}")`, backgroundRepeat: "no-repeat",
                      backgroundSize: `${ZOOM_PCT}%`,
                      backgroundPosition: `${(Math.min(1 - lens, Math.max(0, pos.x - lens / 2)) / (1 - lens)) * 100}% ${(Math.min(1 - lens, Math.max(0, pos.y - lens / 2)) / (1 - lens)) * 100}%` }}>
          {image.caption && (
            <span className="absolute inset-x-0 bottom-0 bg-slate-900/85 px-2 py-1 text-center text-[11px] font-semibold text-white">
              {image.caption}
            </span>
          )}
        </div>
      )}
    </div>
  );
}

/** Full-screen viewer: fit to screen or actual pixels (1:1, scrollable). Esc closes; arrows switch images. */
export function Lightbox({ images, index, onClose }: { images: ViewerImage[]; index: number; onClose: () => void }) {
  const [i, setI] = useState(index);
  const [actual, setActual] = useState(false);
  const closeBtn = useRef<HTMLButtonElement>(null);
  const opener = useRef<Element | null>(null);
  const img = images[i];

  useEffect(() => {
    opener.current = document.activeElement;
    closeBtn.current?.focus();
    return () => { (opener.current as HTMLElement | null)?.focus?.(); };
  }, []);

  const step = useCallback((d: number) => { setI((x) => (x + d + images.length) % images.length); setActual(false); },
                           [images.length]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.stopPropagation(); onClose(); }
      else if (e.key === "ArrowRight" && images.length > 1) step(1);
      else if (e.key === "ArrowLeft" && images.length > 1) step(-1);
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [onClose, step, images.length]);

  if (!img) return null;
  return (
    <div role="dialog" aria-modal="true" aria-label={img.alt} className="fixed inset-0 z-[60] flex flex-col bg-slate-950/95">
      <div className="flex items-center justify-between gap-3 px-4 py-2 text-sm text-white">
        <span className="truncate">{img.label ?? img.alt}{images.length > 1 && ` · ${i + 1} / ${images.length}`}</span>
        <div className="flex gap-2">
          {images.length > 1 && (
            <>
              <button onClick={() => step(-1)} className="rounded border border-white/40 px-2 py-0.5" aria-label="Previous image">‹</button>
              <button onClick={() => step(1)} className="rounded border border-white/40 px-2 py-0.5" aria-label="Next image">›</button>
            </>
          )}
          <button onClick={() => setActual((a) => !a)} className="rounded border border-white/40 px-2 py-0.5">
            {actual ? "Fit to screen" : "Actual size (1:1)"}
          </button>
          <button ref={closeBtn} onClick={onClose} className="rounded border border-white/40 px-2 py-0.5">Close</button>
        </div>
      </div>
      <div className={`flex flex-1 overflow-auto ${actual ? "" : "items-center justify-center"}`} onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
        <img src={img.src} alt={img.alt}
             className={actual ? "m-auto max-w-none" : "max-h-[calc(100vh-7rem)] max-w-full object-contain"} />
      </div>
      {img.caption && (
        <p className="bg-slate-900 px-4 py-2 text-center text-sm font-semibold text-white">{img.caption}</p>
      )}
    </div>
  );
}

/** Before/after slider: drag, click or use the arrow keys (it is a range input). Both images share one frame. */
export function CompareSlider({ before, after, caption }: { before: ViewerImage; after: ViewerImage; caption?: string | null }) {
  const [v, setV] = useState(50);
  const [ratio, setRatio] = useState<number | null>(null);
  const box = useRef<HTMLDivElement>(null);

  function fromPointer(clientX: number) {
    const r = box.current?.getBoundingClientRect();
    if (r) setV(Math.round(Math.min(100, Math.max(0, ((clientX - r.left) / r.width) * 100))));
  }

  return (
    <div>
      <div ref={box} className="relative w-full select-none overflow-hidden rounded-lg border border-slate-200 bg-slate-100"
           style={ratio ? { aspectRatio: String(ratio) } : undefined}
           onPointerDown={(e) => { (e.target as HTMLElement).setPointerCapture?.(e.pointerId); fromPointer(e.clientX); }}
           onPointerMove={(e) => { if (e.buttons) fromPointer(e.clientX); }}>
        <img src={after.src} alt={after.alt} draggable={false}
             onLoad={(e) => setRatio(e.currentTarget.naturalWidth / e.currentTarget.naturalHeight)}
             className="absolute inset-0 h-full w-full object-contain object-top" />
        {/* The preview is taller than the photo (caption band added below it): both are top-aligned, same width. */}
        <img src={before.src} alt={before.alt} draggable={false}
             className="absolute inset-0 h-full w-full object-contain object-top" style={{ clipPath: `inset(0 ${100 - v}% 0 0)` }} />
        <span aria-hidden="true" className="absolute inset-y-0 w-0.5 bg-white shadow" style={{ left: `${v}%` }} />
        <span aria-hidden="true" className="absolute top-2 left-2 rounded bg-slate-900/80 px-1.5 py-0.5 text-[10px] font-semibold text-white">{before.label ?? "Before"}</span>
        <span aria-hidden="true" className="absolute top-2 right-2 rounded bg-slate-900/80 px-1.5 py-0.5 text-[10px] font-semibold text-white">{after.label ?? "After"}</span>
      </div>
      <label className="mt-1 block text-[11px] text-slate-600">
        <span className="sr-only">Compare your photo and the preview</span>
        <input type="range" min={0} max={100} value={v} onChange={(e) => setV(Number(e.target.value))}
               aria-label="Compare your photo (left) and the preview (right)" className="w-full" />
      </label>
      {caption && <p className="text-xs font-semibold text-slate-700">{caption}</p>}
    </div>
  );
}
