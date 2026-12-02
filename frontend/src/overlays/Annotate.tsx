import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { resolveScenario, SCENARIOS } from "../scenarios";
import { useStore } from "../store/useStore";
import { ANNOTATIONS, type Callout, type CalloutKind, type SetId } from "./annotations";

// Annotate overlay (CLAUDE.md §11.5): numbered callouts and a legend on the key elements of each scenario screen,
// for clean report screenshots. It only points at what the app rendered; it never adds a value of its own.

const TONE: Record<CalloutKind, { ring: string; badge: string; chip: string }> = {
  friction: { ring: "border-rose-500", badge: "bg-rose-600", chip: "bg-rose-100 text-rose-900" },
  fix: { ring: "border-emerald-500", badge: "bg-emerald-600", chip: "bg-emerald-100 text-emerald-900" },
  guard: { ring: "border-indigo-500", badge: "bg-indigo-600", chip: "bg-indigo-100 text-indigo-900" },
};

function find(c: Callout): HTMLElement | null {
  for (const el of document.querySelectorAll<HTMLElement>(c.sel)) {
    if (el.closest("[data-annotate-ui]")) continue;
    if (c.text && !(el.textContent ?? "").toLowerCase().includes(c.text.toLowerCase())) continue;
    const r = el.getBoundingClientRect();
    if (r.width > 0 && r.height > 0) return el;
  }
  return null;
}

/** Which callout set fits the current screen: the active scenario on its own page, else the catalog set on "/". */
export function useAnnotationSet(): SetId | null {
  const { pathname } = useLocation();
  const { scenarioId, mode, catalogFilters } = useStore();
  if (scenarioId === 7 && pathname === "/" && catalogFilters.activity === "running") return "s7";
  if (scenarioId && scenarioId !== 7) {
    const s = SCENARIOS.find((x) => x.id === scenarioId);
    if (s && resolveScenario(s, mode).path === pathname) return `s${scenarioId}` as SetId;
  }
  return pathname === "/" ? "catalog" : null;
}

interface Placed { n: number; rect: DOMRect | null; x: number; y: number }

export function Annotate() {
  const { annotate, mode, inspector } = useStore();
  const setId = useAnnotationSet();
  const set = setId ? ANNOTATIONS[setId][mode] : null;
  const kind: CalloutKind = setId === "s7" ? "guard" : mode === "failing" ? "friction" : "fix";
  const [placed, setPlaced] = useState<Placed[]>([]);

  useEffect(() => {
    if (!annotate || !set) { setPlaced([]); return; }
    let frame = 0;
    const measure = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const out: Placed[] = [];
        set.callouts.forEach((c, i) => {
          const el = find(c);
          const rect = el ? el.getBoundingClientRect() : null;
          // badge just left of the element's top-left corner, so it never covers the text it points at
          const x = rect ? Math.max(4, rect.left - 30) : 0;
          let y = rect ? Math.max(4, rect.top - 2) : 0;
          // keep badges for neighbouring elements from covering each other
          while (out.some((p) => p.rect && Math.abs(p.x - x) < 24 && Math.abs(p.y - y) < 24)) y += 26;
          out.push({ n: i + 1, rect, x, y });
        });
        setPlaced(out);
      });
    };
    measure();
    const timer = window.setInterval(measure, 400);       // content loads asynchronously; cheap at this size
    window.addEventListener("scroll", measure, true);
    window.addEventListener("resize", measure);
    return () => {
      cancelAnimationFrame(frame);
      window.clearInterval(timer);
      window.removeEventListener("scroll", measure, true);
      window.removeEventListener("resize", measure);
    };
  }, [annotate, set]);

  if (!annotate) return null;
  const tone = TONE[kind];
  return (
    <div data-annotate-ui aria-label="Annotations">
      {placed.map((p) => p.rect && (
        <div key={p.n} aria-hidden>
          <div className={`pointer-events-none fixed z-40 rounded-md border-2 ${tone.ring}`}
               style={{ left: p.rect.left - 3, top: p.rect.top - 3, width: p.rect.width + 6, height: p.rect.height + 6 }} />
          <div className={`pointer-events-none fixed z-40 flex h-6 w-6 items-center justify-center rounded-full text-xs font-bold text-white shadow ${tone.badge}`}
               style={{ left: p.x, top: p.y }}>
            {p.n}
          </div>
        </div>
      ))}
      <aside aria-label="Annotation legend" style={{ pointerEvents: "none" }}
             className={`fixed bottom-4 z-50 w-[360px] ${inspector ? "right-[400px]" : "right-4"} rounded-xl border border-slate-300 bg-white/95 p-3 text-xs shadow-2xl backdrop-blur`}>
        <strong className="text-slate-900">{set?.title ?? "No callouts for this screen"}</strong>
        {set && (
          <ol className="mt-2 space-y-1.5">
            {set.callouts.map((c, i) => {
              const shown = !!placed[i]?.rect;
              return (
                <li key={i} className={`flex items-start gap-2 ${shown ? "" : "opacity-50"}`}>
                  <span className={`mt-px flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[11px] font-bold text-white ${tone.badge}`}>{i + 1}</span>
                  <span className="text-slate-800">
                    {c.label}
                    {c.ref && <span className={`ml-1.5 whitespace-nowrap rounded px-1 py-px text-[10px] font-semibold ${tone.chip}`}>{c.ref}</span>}
                    {!shown && <em className="ml-1 text-slate-500">(not on screen)</em>}
                  </span>
                </li>
              );
            })}
          </ol>
        )}
      </aside>
    </div>
  );
}
