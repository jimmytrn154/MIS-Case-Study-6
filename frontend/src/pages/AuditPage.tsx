import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { AuditEvent, AuditSummary } from "../api/types";
import { Loading } from "../components/Bits";
import { count } from "../lib/format";
import { REPLAY } from "../api/replay";
import { useStore } from "../store/useStore";

const usd = (v: number | null | undefined, d = 4) => (v == null ? "—" : `$${v.toFixed(d)}`);

const KIND_STYLE: Record<string, string> = {
  user_msg: "border-slate-300 bg-white",
  guard: "border-sky-200 bg-sky-50",
  model_call: "border-violet-200 bg-violet-50",
  tool_call: "border-amber-200 bg-amber-50",
  tool_result: "border-amber-200 bg-white",
  escalation: "border-rose-200 bg-rose-50",
  final: "border-emerald-300 bg-emerald-50",
  tryon: "border-fuchsia-200 bg-fuchsia-50",
};

function EventRow({ e }: { e: AuditEvent }) {
  const p = e.payload as Record<string, any>;
  let title = e.kind.replace("_", " ");
  let body: React.ReactNode = null;
  if (e.kind === "user_msg") body = <p className="text-sm">“{p.text}”{p.context_sku && <span className="text-slate-500"> · viewing {p.context_sku}</span>}</p>;
  if (e.kind === "guard") {
    const tone = p.verdict === "block" ? "text-rose-700" : p.verdict === "fix" ? "text-amber-700" : "text-emerald-700";
    title = `guard · ${p.stage ?? ""}${p.attempt ? ` #${p.attempt}` : ""}`;
    body = <p className="text-sm"><code>{p.check}</code> <strong className={tone}>{p.verdict}</strong>{p.detail ? <span className="text-slate-600"> — {String(p.detail)}</span> : null}</p>;
  }
  if (e.kind === "model_call") body = (
    <p className="text-sm"><code>{p.model}</code> · {p.usage?.input_tokens} in / {p.usage?.output_tokens} out tokens
      {p.function_calls?.length ? <> · requested {p.function_calls.join(", ")}</> : <> · answer</>}
      <span className="text-slate-500"> · {usd(e.cost_usd, 5)} · {e.latency_ms} ms</span></p>);
  if (e.kind === "tool_call") body = <p className="text-sm"><code>{p.name}</code>({p.arguments})</p>;
  if (e.kind === "tool_result") body = (
    <details className="text-xs"><summary className="cursor-pointer"><code>{p.name}</code> result</summary>
      <pre className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap">{JSON.stringify(p.result, null, 1)}</pre></details>);
  if (e.kind === "tryon") {
    // Try-on events never hold image data: only SKU, checks, cost and non-identifying photo info.
    title = `try-on · ${p.stage}`;
    if (p.stage === "request") body = <p className="text-sm">{p.sku_id} colour {p.color_code ?? "—"} · quality {p.quality} · note “{p.note || "—"}” · consents {Object.values(p.consents ?? {}).every(Boolean) ? "all ticked" : JSON.stringify(p.consents)}</p>;
    if (p.stage === "guard") {
      const tone = p.verdict === "block" ? "text-rose-700" : "text-emerald-700";
      body = <p className="text-sm"><code>{p.check}</code> <strong className={tone}>{p.verdict}</strong>{p.detail ? <span className="text-slate-600"> — {String(p.detail)}</span> : null}</p>;
    }
    if (p.stage === "model_call") body = (
      <p className="text-sm"><code>{p.model}</code> · {p.quality} · {p.usage?.input_image_tokens} image-in / {p.usage?.input_text_tokens} text-in / {p.usage?.output_tokens} out tokens
        <span className="text-slate-500"> · {usd(e.cost_usd, 5)} · {e.latency_ms} ms · prompt {p.prompt_version}</span></p>);
    if (p.stage === "final") body = (
      <p className="text-sm">{p.ok ? <strong className="text-emerald-700">Watermarked preview returned</strong> : <strong className="text-rose-700">Refused: {p.refused?.reason}</strong>}
        {p.photo && <span className="text-slate-600"> · photo {p.photo.format} {p.photo.orig_px?.join("×")} → {p.photo.sent_px?.join("×")}, EXIF {p.photo.exif_removed ? "removed" : "none"}, not stored</span>}
        <span className="text-slate-500"> · {usd(p.cost_usd, 5)}</span></p>);
  }
  if (e.kind === "escalation") body = <p className="text-sm">Ticket {p.ticket_id} → <code>{p.queue}</code> ({p.source}): {p.reason}</p>;
  if (e.kind === "final") body = (
    <div className="text-sm">
      <p>{p.output?.answer}</p>
      {p.original_text && (
        <details className="mt-1 text-xs text-rose-800"><summary className="cursor-pointer">Blocked original (not shown to shopper)</summary>
          <pre className="whitespace-pre-wrap">{p.original_text}</pre></details>)}
      <p className="mt-1 text-xs text-slate-600">Turn cost {usd(p.turn_cost_usd, 5)}{p.output?.escalate ? ` · escalated to ${p.output.escalate.queue}` : ""}</p>
    </div>);
  return (
    <li className={`rounded-lg border p-2 ${KIND_STYLE[e.kind] ?? "border-slate-200 bg-white"}`}>
      <div className="mb-0.5 flex justify-between text-[11px] uppercase tracking-wide text-slate-500">
        <span>{title}</span><span>{e.ts.slice(11, 23)}</span>
      </div>
      {body}
    </li>
  );
}

export function AuditPage() {
  const [params, setParams] = useSearchParams();
  const { status, setStatus, sessionId } = useStore();
  const [summary, setSummary] = useState<AuditSummary | null>(null);
  const [events, setEvents] = useState<AuditEvent[] | null>(null);
  const [refresh, setRefresh] = useState(0);
  const selected = params.get("turn") ?? summary?.turns[0]?.turn_id ?? null;

  useEffect(() => { api.auditSummary().then(setSummary).catch(() => undefined); }, [refresh]);
  useEffect(() => { if (selected) api.auditTurn(selected).then((r) => setEvents(r.events)); }, [selected, refresh]);

  const toggle = async () => {
    await api.setKillswitch(!status?.killswitch);
    setStatus(await api.status(sessionId));
    setRefresh((n) => n + 1);
  };
  const caps = status?.caps;
  const tc = status?.tryon_caps;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start gap-4">
        <div>
          <h1 className="text-xl font-bold">Audit</h1>
          <p className="text-xs text-slate-500">Every model call, tool call and guardrail verdict, per turn. Model: <code>{status?.chat_model}</code>.</p>
        </div>
        <div className="ml-auto flex flex-wrap items-stretch gap-3">
          <section className="rounded-xl border border-slate-200 bg-white p-3 text-sm">
            <h2 className="text-xs font-semibold uppercase text-slate-500">Kill switch</h2>
            <button onClick={toggle} role="switch" aria-checked={!!status?.killswitch} disabled={REPLAY}
                    title={REPLAY ? "Replay mode: the kill switch works in the live app (recorded state shown)" : undefined}
                    className={`mt-1 rounded-full px-3 py-1 text-sm font-semibold text-white ${status?.killswitch ? "bg-rose-600" : "bg-emerald-600"}`}>
              {status?.killswitch ? "AI paused — turn on" : "AI on — pause"}
            </button>
          </section>
          <section className="rounded-xl border border-slate-200 bg-white p-3 text-sm">
            <h2 className="text-xs font-semibold uppercase text-slate-500">Cost caps ({caps?.status})</h2>
            {caps ? (
              <dl className="mt-1 grid grid-cols-[auto_auto] gap-x-3 text-xs">
                <dt>This session</dt><dd className={caps.session_hit ? "font-bold text-rose-700" : ""}>{usd(caps.session_spend_usd)} / {usd(caps.session_cap_usd, 2)}</dd>
                <dt>Today (all sessions)</dt><dd className={caps.daily_hit ? "font-bold text-rose-700" : ""}>{usd(caps.daily_spend_usd)} / {usd(caps.daily_cap_usd, 2)}</dd>
                <dt>Admin override</dt><dd>{caps.override ? <strong className="text-amber-700">ON (development)</strong> : "off"}</dd>
                <dt>Today: chat / NL search</dt><dd>{usd(status?.spend_split.today.chat_usd)} / {usd(status?.spend_split.today.nl_search_usd, 5)}</dd>
                {status?.spend_split.session && (<><dt>Session: chat / NL search</dt><dd>{usd(status.spend_split.session.chat_usd)} / {usd(status.spend_split.session.nl_search_usd, 5)}</dd></>)}
              </dl>
            ) : <Loading />}
          </section>
          <section className="rounded-xl border border-slate-200 bg-white p-3 text-sm" aria-label="Try-on caps">
            <h2 className="text-xs font-semibold uppercase text-slate-500">Try-on caps (separate)</h2>
            {tc ? (
              <dl className="mt-1 grid grid-cols-[auto_auto] gap-x-3 text-xs">
                <dt>This session</dt><dd className={tc.session_hit ? "font-bold text-rose-700" : ""}>{tc.session_used} / {tc.session_max} previews</dd>
                <dt>Today (all sessions)</dt><dd className={tc.daily_hit ? "font-bold text-rose-700" : ""}>{usd(tc.daily_spend_usd)} / {usd(tc.daily_cap_usd, 2)} · {count(tc.daily_count, "preview")}</dd>
                <dt>Today: try-on spend</dt><dd>{usd(status?.spend_split.today.tryon_usd)}</dd>
                <dt>Image model</dt><dd><code>{status?.image_model}</code></dd>
              </dl>
            ) : <Loading />}
          </section>
          <section className="rounded-xl border border-slate-200 bg-white p-3 text-sm">
            <h2 className="text-xs font-semibold uppercase text-slate-500">Measured cost (chat turn · NL query · try-on preview)</h2>
            {summary ? (
              <p className="mt-1 text-xs">
                {count(summary.cost.turns, "turn")} · mean {usd(summary.cost.mean_usd)} · median {usd(summary.cost.median_usd)}
                <br />range {usd(summary.cost.min_usd)}–{usd(summary.cost.max_usd)} · total {usd(summary.cost.total_usd)}
                <br />NL search ({status?.nl_search_model}): {summary.nl_cost.queries} queries · mean {usd(summary.nl_cost.mean_usd, 6)} · median {usd(summary.nl_cost.median_usd, 6)}
                {Object.entries(summary.tryon_cost.by_quality).map(([q, st]) => (
                  <span key={q}><br />Try-on preview ({q}): {st.previews} · mean {usd(st.mean_usd)} · median {usd(st.median_usd)}</span>
                ))}
                <br /><span className="text-slate-500">Try-on figures: current prompt <code>{summary.tryon_cost.prompt_version}</code> only.</span>
              </p>
            ) : <Loading />}
          </section>
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-[320px_1fr]">
        <section aria-label="Turns">
          <div className="mb-1 flex items-center justify-between">
            <h2 className="text-sm font-semibold">Recent turns</h2>
            <button onClick={() => setRefresh((n) => n + 1)} className="text-xs text-sky-700 underline">Refresh</button>
          </div>
          <ul className="space-y-1.5">
            {summary?.turns.map((t) => (
              <li key={t.turn_id}>
                <button onClick={() => setParams({ turn: t.turn_id })}
                        className={`w-full rounded-lg border p-2 text-left text-xs ${t.turn_id === selected ? "border-slate-900 bg-white" : "border-slate-200 bg-white/60"}`}>
                  <span className="block truncate font-medium">{t.user_msg ?? "—"}</span>
                  <span className="text-slate-500">{t.model_calls} model · {t.tool_calls} tools · {usd(t.cost_usd)}
                    {t.final?.output.escalate ? ` · → ${t.final.output.escalate.queue}` : ""}{t.final?.original_text ? " · retried" : ""}</span>
                </button>
              </li>
            ))}
            {summary && summary.turns.length === 0 && <li className="text-xs text-slate-500">No turns yet.</li>}
          </ul>
        </section>
        <section aria-label="Turn timeline">
          <h2 className="mb-1 text-sm font-semibold">Timeline {selected && <code className="text-xs font-normal text-slate-500">{selected}</code>}</h2>
          {events ? <ol className="space-y-1.5">{events.map((e) => <EventRow key={e.id} e={e} />)}</ol> : <p className="text-xs text-slate-500">Select a turn.</p>}
        </section>
      </div>
    </div>
  );
}
