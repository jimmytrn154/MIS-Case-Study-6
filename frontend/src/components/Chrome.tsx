import { Link, useNavigate } from "react-router-dom";
import { replayInfo } from "../api/mockClient";
import { REPLAY } from "../api/replay";
import { resolveScenario, SCENARIOS } from "../scenarios";
import { useStore } from "../store/useStore";

// Persistent disclaimer on every page (CLAUDE.md §9). Never UA logos in our chrome.
export function DisclaimerBanner() {
  return (
    <div role="note" className="bg-amber-100 px-4 py-1.5 text-center text-xs font-medium text-amber-950">
      Academic prototype — not affiliated with Under Armour. Store stock is simulated.
    </div>
  );
}

/** Persistent badge in the offline replay build (CLAUDE.md §13). */
export function ReplayBadge() {
  if (!REPLAY) return null;
  const info = replayInfo();
  return (
    <div role="note" data-rule="replay.badge" className="bg-indigo-700 px-4 py-1 text-center text-xs font-semibold text-white"
         title={`Recorded ${info.recordedAt} · ${info.fixtures} recorded responses`}>
      Replay mode — recorded AI sessions
      <span className="ml-2 font-normal text-indigo-200">recorded {info.recordedAt.slice(0, 10)} · nothing is sent anywhere</span>
    </div>
  );
}

export function SimulatedTag({ title }: { title?: string }) {
  return (
    <span
      title={title ?? "Simulated store stock (seed 42), not real inventory"}
      className="ml-1.5 inline-flex items-center rounded border border-violet-300 bg-violet-50 px-1 py-px align-middle text-[10px] font-bold tracking-wider text-violet-800"
    >
      SIMULATED
    </span>
  );
}

export function Header() {
  const { mode, setMode, inspector, toggleInspector, annotate, toggleAnnotate, cart } = useStore();
  const count = cart.reduce((n, l) => n + l.qty, 0);
  const failing = mode === "failing";
  return (
    <header className={`border-b ${failing ? "border-stone-300 bg-stone-100" : "border-slate-200 bg-white"}`}>
      <div className="mx-auto flex max-w-6xl items-center gap-4 px-4 py-3">
        <Link to="/" className="text-lg font-bold tracking-tight text-slate-900">
          Turnaround Storefront <span className="font-normal text-slate-500">· prototype</span>
        </Link>
        <div className="ml-auto flex items-center gap-3">
          <div role="radiogroup" aria-label="Storefront mode" className="flex rounded-full border border-slate-300 bg-white p-0.5 text-sm">
            {(["failing", "turnaround"] as const).map((m) => (
              <button
                key={m}
                role="radio"
                aria-checked={mode === m}
                onClick={() => setMode(m)}
                className={`rounded-full px-3 py-1 font-medium transition ${
                  mode === m
                    ? m === "failing" ? "bg-rose-600 text-white" : "bg-emerald-600 text-white"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                {m === "failing" ? "Failing (today)" : "Turnaround"}
              </button>
            ))}
          </div>
          <button
            onClick={toggleInspector}
            aria-pressed={inspector}
            className={`rounded-md border px-3 py-1 text-sm font-medium ${
              inspector ? "border-sky-600 bg-sky-600 text-white" : "border-slate-300 bg-white text-slate-700"
            }`}
          >
            Inspector {inspector ? "on" : "off"}
          </button>
          <button
            onClick={toggleAnnotate}
            aria-pressed={annotate}
            className={`rounded-md border px-3 py-1 text-sm font-medium ${
              annotate ? "border-fuchsia-600 bg-fuchsia-600 text-white" : "border-slate-300 bg-white text-slate-700"
            }`}
          >
            Annotate {annotate ? "on" : "off"}
          </button>
          <Link to="/audit" className="rounded-md border border-slate-300 bg-white px-3 py-1 text-sm font-medium text-slate-800">
            Audit
          </Link>
          <Link to="/redteam" className="rounded-md border border-slate-300 bg-white px-3 py-1 text-sm font-medium text-slate-800">
            Red team
          </Link>
          <Link to="/cart" className="rounded-md border border-slate-300 bg-white px-3 py-1 text-sm font-medium text-slate-800">
            Cart ({count})
          </Link>
        </div>
      </div>
    </header>
  );
}

export function ScenarioBar() {
  const { mode, scenarioId, setScenario, loadCart, setCatalogFilters, openAssistant, closeAssistant } = useStore();
  const navigate = useNavigate();
  return (
    <nav aria-label="Demo scenarios" className="border-b border-slate-200 bg-slate-50">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-1.5 px-4 py-2 text-xs">
        <span className="mr-1 font-semibold text-slate-500">Scenarios</span>
        {SCENARIOS.map((s) => (
          <button
            key={s.id}
            disabled={!!s.disabled}
            title={s.disabled ?? s.summary}
            onClick={() => {
              const r = resolveScenario(s, mode);
              setScenario(s.id);
              if (r.cart) loadCart(r.cart.lines, r.cart.code, r.cart.preferred);
              setCatalogFilters(s.filters ?? {});
              useStore.getState().setNl({ query: "", unmapped: [], notice: null, turnId: null });
              if (s.assistantDraft && mode === "turnaround") openAssistant(s.assistantDraft); else closeAssistant();
              navigate(r.path);
            }}
            className={`rounded-full border px-2.5 py-1 font-medium ${
              s.disabled
                ? "cursor-not-allowed border-dashed border-slate-300 text-slate-400"
                : scenarioId === s.id
                  ? "border-slate-900 bg-slate-900 text-white"
                  : "border-slate-300 bg-white text-slate-700 hover:border-slate-500"
            }`}
          >
            {s.id}. {s.title}
          </button>
        ))}
      </div>
    </nav>
  );
}
