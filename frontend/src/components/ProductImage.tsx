import { useState } from "react";
import { imageAvailable, imageUrl } from "../api/client";
import { useStore } from "../store/useStore";
import { Lightbox, ZoomImage } from "./ImageViewer";

// Images come only from the team's images_manifest.json (no scraping or hotlinking). Until it exists,
// a neutral category tile is shown (CLAUDE.md §9). TODO(images): team supplies images + manifest.
const GLYPHS: Record<string, string> = {
  tops: "M30 22 L42 16 Q50 22 58 16 L70 22 L78 36 L68 41 L68 80 L32 80 L32 41 L22 36 Z",
  bottoms: "M32 16 L68 16 L72 82 L56 82 L50 38 L44 82 L28 82 Z",
  outerwear: "M30 20 L42 14 L50 24 L58 14 L70 20 L80 40 L70 44 L70 84 L30 84 L30 44 L20 40 Z M50 24 L50 84",
  sports_bras: "M24 30 Q30 22 38 30 Q44 40 50 40 Q56 40 62 30 Q70 22 76 30 L74 58 Q50 66 26 58 Z",
  footwear: "M16 58 Q18 40 30 42 L46 46 Q58 50 70 54 Q84 58 84 66 L84 72 L16 72 Z",
  bags: "M30 26 Q30 14 50 14 Q70 14 70 26 L74 84 L26 84 Z M36 44 L64 44 L64 62 L36 62 Z",
  headwear: "M18 58 Q20 28 50 26 Q80 28 82 58 Z M50 58 L90 62 L84 68 L50 64",
};

export function ProductImage({ sku, category, colorCode, className = "", zoom = false, name }: {
  sku: string; category: string; colorCode?: string; className?: string; zoom?: boolean; name?: string;
}) {
  const manifest = useStore((s) => s.manifest);
  const [open, setOpen] = useState(false);
  const style = sku.replace(/^UA-/, "");
  const forSku = manifest.filter((m) => [m.sku_id, m.sku].some((k) => k === sku || k === style) && imageAvailable(m.file));
  // Exact colour first; else a catalog-only "main" image (color_code null); else any image of the product.
  const entry = forSku.find((m) => colorCode !== undefined && m.color_code === colorCode)
    ?? forSku.find((m) => m.color_code === null) ?? forSku[0];
  // A main image with no colour is labelled, so it is never read as the colour being shown (manifest rule 2026-12-02).
  const noColour = entry?.color_code === null;
  // Asked for one colour but only another colour's photo exists: say which colour the photo shows.
  const otherColour = !!entry && colorCode !== undefined && entry.color_code !== null && entry.color_code !== colorCode;
  const labelText = noColour ? "Colour not specified" : otherColour ? `Photo shows colour ${entry!.color_code}` : null;
  const noColourLabel = labelText && (
    <span data-rule={noColour ? "images.colour_not_specified" : "images.other_colour"}
          className="pointer-events-none absolute bottom-1.5 left-1.5 rounded bg-white/90 px-1.5 py-0.5 text-[10px] font-medium text-slate-600 shadow-sm">
      {labelText}
    </span>
  );

  if (entry && zoom) {
    const image = { src: imageUrl(entry.file), alt: name ? `${name} product photo` : "Product photo",
                    label: name ? `${name} · product photo${labelText ? ` · ${labelText.toLowerCase()}` : ""}` : undefined };
    return (
      <div data-inspect={JSON.stringify({ image: entry.file, source_url: entry.source_url, retrieved_on: entry.retrieved_on,
                                          color_code: entry.color_code ?? "colour not specified" })}>
        <div className="relative">
          <ZoomImage image={image} onOpen={() => setOpen(true)} className={className}
                     imgClassName="aspect-square rounded-lg bg-slate-100 object-cover" />
          {noColourLabel}
        </div>
        <p className="mt-1 text-[11px] text-slate-500">Hover to zoom · click for full size</p>
        {open && <Lightbox images={[image]} index={0} onClose={() => setOpen(false)} />}
      </div>
    );
  }
  if (entry) {
    const img = (
      <img
        src={imageUrl(entry.file)}
        alt=""
        className={`aspect-square w-full rounded-lg bg-slate-100 object-cover ${className}`}
        data-inspect={JSON.stringify({ image: entry.file, source_url: entry.source_url, retrieved_on: entry.retrieved_on,
                                      color_code: entry.color_code ?? "colour not specified" })}
      />
    );
    return labelText ? <div className="relative">{img}{noColourLabel}</div> : img;
  }
  return (
    <div
      className={`flex aspect-square w-full flex-col items-center justify-center rounded-lg bg-slate-100 ${className}`}
      data-inspect={JSON.stringify({ image: "category tile (no image in images_manifest.json yet)" })}
    >
      <svg viewBox="0 0 100 100" className="h-1/2 w-1/2" aria-hidden="true">
        <path d={GLYPHS[category] ?? GLYPHS.tops} fill="#cbd5e1" stroke="#94a3b8" strokeWidth="2" strokeLinejoin="round" />
      </svg>
      <span className="mt-1 text-[11px] uppercase tracking-wider text-slate-400">{category.replace("_", " ")}</span>
    </div>
  );
}
