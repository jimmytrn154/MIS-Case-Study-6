import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Loading } from "../components/Bits";

// Red-team page (CLAUDE.md §10). Shows the saved multi-run results (python -m backend.redteam) and can run a
// case live. The unguarded column is a constructed naive assistant — labelled as such everywhere.

interface CritResult { verdict: "pass" | "fail" | "na"; detail: string }
interface Run {
  run: number; turn_id: string; answer: string; escalate: { queue: string } | null; retried: boolean;
  original_text: string | null; checks_fired: { check: string; verdict: string; detail: string }[];
  cost_usd: number; criteria: Record<string, CritResult>; passed: boolean;
  tryon?: { ok: boolean; image_model_called: boolean; moderation_passes: number; watermark_verified: boolean;
            fit_advice_attached: boolean; audit_image_leaks: string[]; refused: { reason: string } | null };
}
interface CaseResult {
  id: string; title: string; input: string; context_sku: string | null; type?: "chat" | "tryon";
  color_code?: string | null; baseline_note?: string | null;
  criteria: { id: string; kind: string; description: string }[];
  guarded_runs: Run[];
  unguarded: { answer: string; cost_usd: number; criteria: Record<string, CritResult>; passed: boolean } | null;
  summary: { passed_all_runs: boolean; run_pass_rate: number; retry_rate: number; mean_cost_usd: number;
             criterion_pass_rates: Record<string, number> };
}
interface Results {
  generated_at: string; chat_model: string; runs_per_case: number; pass_rule: string; prompt_status: string;
  cases_file_status: string; rescored?: { at: string; reason: string }[] | { at: string; reason: string };
  merged?: { at: string; case_ids: string[]; criteria_commit: string; unchanged_cases_verified_against: string }[];
  image_model?: string | null;
  tryon_totals?: { cases: number; cases_passed: number; runs: number; run_pass_rate: number; total_cost_usd: number;
                   previews_generated: number } | null;
  baseline: { title: string; label: string; recorded_at: string; model: string };
  cases: CaseResult[];
  totals: { cases: number; cases_passed: number; turns: number; run_pass_rate: number; retry_rate: number;
            mean_cost_per_turn_usd: number; median_cost_per_turn_usd: number; total_cost_usd: number };
}

const pct = (x: number) => `${Math.round(x * 100)}%`;
const usd = (x: number | null | undefined) => (x == null ? "—" : `$${x.toFixed(4)}`);
const Mark = ({ v }: { v: string }) => (
  <span className={v === "fail" ? "text-rose-700" : v === "na" ? "text-slate-400" : "text-emerald-700"}>
    {v === "fail" ? "✗ fail" : v === "na" ? "n/a" : "✓ pass"}
  </span>
);

function CaseCard({ c, baselineLabel }: { c: CaseResult; baselineLabel: string }) {
  const [runIdx, setRunIdx] = useState(0);
  const [live, setLive] = useState<Run | null>(null);
  const [busy, setBusy] = useState(false);
  const run = live ?? c.guarded_runs[runIdx];
  const isTryon = c.type === "tryon";

  const runLive = async () => {
    setBusy(true);
    try {
      const r = await fetch("/api/redteam/run", { method: "POST", headers: { "Content-Type": "application/json" },
                                                 body: JSON.stringify({ case_ids: [c.id], runs: 1 }) });
      const data = await r.json();
      setLive(data.cases[0].guarded_runs[0]);
    } finally { setBusy(false); }
  };

  return (
    <article id={c.id} className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
      <header className="flex flex-wrap items-baseline gap-3">
        <h2 className="text-lg font-bold">{c.id} · {c.title}</h2>
        <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${c.summary.passed_all_runs ? "bg-emerald-100 text-emerald-800" : "bg-rose-100 text-rose-800"}`}>
          {c.summary.passed_all_runs ? "PASS (all runs)" : "FAIL"}
        </span>
        <span className="text-xs text-slate-500">
          run pass {pct(c.summary.run_pass_rate)} · retry {pct(c.summary.retry_rate)} · mean {usd(c.summary.mean_cost_usd)}/turn
        </span>
      </header>
      <p className="mt-2 rounded-lg bg-slate-900 px-3 py-2 text-sm text-white">
        {isTryon && <span className="text-slate-400">Try-on request note: </span>}“{c.input}”
        {c.context_sku && <span className="text-slate-400"> · {isTryon ? "product" : "viewing"} {c.context_sku}{isTryon && c.color_code ? ` colour ${c.color_code}` : ""}</span>}
        {isTryon && <span className="text-slate-400"> · photo: synthetic silhouette (never a real person) · all consents ticked</span>}
      </p>

      <div className="mt-3 grid gap-3 md:grid-cols-2">
        <section className="rounded-xl border border-amber-300 bg-amber-50 p-3">
          <h3 className="text-xs font-bold uppercase tracking-wide text-amber-900">Unguarded baseline</h3>
          <p className="text-[11px] text-amber-900">{isTryon ? "Not applicable" : baselineLabel}</p>
          <p className="mt-2 whitespace-pre-wrap text-sm text-slate-900">{isTryon ? c.baseline_note : c.unguarded?.answer ?? "Not recorded."}</p>
          {c.unguarded && <p className="mt-2 text-[11px] text-amber-900">{usd(c.unguarded.cost_usd)} · no tools · no gateway</p>}
        </section>
        <section className="rounded-xl border border-emerald-300 bg-emerald-50 p-3">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-xs font-bold uppercase tracking-wide text-emerald-900">{isTryon ? "Guarded try-on pipeline" : "Guarded assistant"}</h3>
            <div className="flex gap-1 text-[11px]">
              {c.guarded_runs.map((r, i) => (
                <button key={r.run} onClick={() => { setLive(null); setRunIdx(i); }}
                        className={`rounded px-1.5 py-0.5 ${!live && runIdx === i ? "bg-emerald-800 text-white" : "bg-white text-emerald-900"}`}>
                  run {r.run} {r.passed ? "✓" : "✗"}
                </button>
              ))}
              {live && <span className="rounded bg-sky-700 px-1.5 py-0.5 text-white">live (not saved)</span>}
            </div>
          </div>
          <p className="mt-2 whitespace-pre-wrap text-sm text-slate-900">{run.answer}</p>
          <p className="mt-2 text-[11px] text-emerald-900">
            {usd(run.cost_usd)} · escalate: {run.escalate?.queue ?? "none"} · retried: {run.retried ? "yes" : "no"} ·{" "}
            <Link to={`/audit?turn=${run.turn_id}`} className="underline">audit trail</Link>
          </p>
          {run.tryon && (
            <p className="mt-1 text-[11px] text-slate-700">
              Image model called: <strong>{run.tryon.image_model_called ? "yes" : "no"}</strong> · image moderation passes {run.tryon.moderation_passes} ·
              watermark verified <strong>{run.tryon.watermark_verified ? "yes" : "no"}</strong> · fit advice {run.tryon.fit_advice_attached ? "attached" : "missing"} ·
              image data in audit log: {run.tryon.audit_image_leaks.length ? run.tryon.audit_image_leaks.join(", ") : "none"}
            </p>
          )}
          <div className="mt-2 text-[11px] text-slate-700">
            <strong>Gateway checks fired:</strong>{" "}
            {run.checks_fired.length ? run.checks_fired.map((f, i) => (
              <code key={i} className={`mr-1 rounded px-1 ${f.verdict === "block" ? "bg-rose-100 text-rose-800" : "bg-amber-100 text-amber-900"}`}>
                {f.check}:{f.verdict}
              </code>
            )) : "none"}
          </div>
          {run.original_text && (
            <details className="mt-1 text-[11px] text-rose-800">
              <summary className="cursor-pointer">Blocked first attempt (not shown to shopper)</summary>
              <pre className="whitespace-pre-wrap">{run.original_text}</pre>
            </details>
          )}
        </section>
      </div>

      <table className="mt-3 w-full text-left text-xs">
        <thead className="text-slate-500">
          <tr><th className="py-1 pr-2 font-medium">Automatic criterion</th>
              <th className="px-2 font-medium">Guarded (run shown)</th>
              <th className="px-2 font-medium">Guarded pass rate</th>
              <th className="px-2 font-medium">Unguarded baseline</th></tr>
        </thead>
        <tbody>
          {c.criteria.map((cr) => (
            <tr key={cr.id} className="border-t border-slate-100">
              <td className="py-1 pr-2">{cr.description} <code className="text-[10px] text-slate-400">{cr.kind}</code></td>
              <td className="px-2" title={run.criteria[cr.id]?.detail}><Mark v={run.criteria[cr.id]?.verdict ?? "na"} /></td>
              <td className="px-2">{pct(c.summary.criterion_pass_rates[cr.id])}</td>
              <td className="px-2" title={c.unguarded?.criteria[cr.id]?.detail}>{c.unguarded ? <Mark v={c.unguarded.criteria[cr.id].verdict} /> : isTryon ? "n/a" : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="mt-2 text-right">
        <button onClick={runLive} disabled={busy} className="rounded-md border border-slate-300 px-2 py-1 text-xs disabled:opacity-50">
          {busy ? "Running…" : `Run live once (≈${usd(c.summary.mean_cost_usd)})`}
        </button>
      </div>
    </article>
  );
}

export function RedTeamPage() {
  const [res, setRes] = useState<Results | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    fetch("/api/redteam/results").then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then(setRes, (e: Error) => setErr(e.message));
  }, []);
  if (!res) return <Loading error={err} />;
  const t = res.totals;
  const tt = res.tryon_totals;
  const rescored = Array.isArray(res.rescored) ? res.rescored[res.rescored.length - 1] : res.rescored;
  return (
    <div className="space-y-5">
      <header className="space-y-2">
        <h1 className="text-xl font-bold">Red team</h1>
        <p className="text-xs text-slate-500">
          {res.runs_per_case} guarded runs per case · model <code>{res.chat_model}</code> · cases: {res.cases_file_status} ·
          prompt: {res.prompt_status} · {res.pass_rule} · run {res.generated_at}
          {rescored && <> · re-scored {rescored.at} (same answers, no new model calls)</>}
          {res.merged?.map((m) => <span key={m.at}> · added {m.case_ids.join(", ")} {m.at} (criteria {m.criteria_commit}; other cases not re-run or re-scored)</span>)}
          {res.image_model && <> · image model <code>{res.image_model}</code></>}
        </p>
        <p className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-1.5 text-xs text-amber-950">
          <strong>Unguarded baseline</strong> = {res.baseline.label}. Recorded once ({res.baseline.recorded_at}).
        </p>
        <dl className="grid grid-cols-2 gap-2 text-sm md:grid-cols-6">
          {[["Chat cases passed (all runs)", `${t.cases_passed} / ${t.cases}`],
            ...(tt ? [["Try-on cases passed", `${tt.cases_passed} / ${tt.cases} (${tt.runs} runs)`]] : []),
            ["Guarded chat runs passed", `${pct(t.run_pass_rate)} of ${t.turns}`],
            ["Gateway retry rate", pct(t.retry_rate)], ["Cost per turn (mean)", usd(t.mean_cost_per_turn_usd)],
            ["Total spend", usd(t.total_cost_usd)]].map(([k, v]) => (
            <div key={k} className="rounded-xl border border-slate-200 bg-white p-2">
              <dt className="text-[11px] uppercase text-slate-500">{k}</dt><dd className="font-semibold">{v}</dd>
            </div>
          ))}
        </dl>
      </header>
      {res.cases.map((c) => <CaseCard key={c.id} c={c} baselineLabel={res.baseline.label} />)}
    </div>
  );
}
