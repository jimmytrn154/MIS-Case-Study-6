import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { api } from "../api/client";
import { replayChatPrompts } from "../api/mockClient";
import { REPLAY, ReplayMiss } from "../api/replay";
import type { ChatResponse, Queue } from "../api/types";
import { humanize } from "../lib/format";
import { useStore } from "../store/useStore";

// Every answer shown here has passed the AI Guardrail Gateway (backend/gateway.py) or been replaced by its
// safe template. The browser never talks to OpenAI and never holds a key.

const QUEUE_LABEL: Record<Queue, string> = {
  fit_specialist: "a fit specialist",
  merchandising: "our product team",
  customer_service: "customer service",
};

export const KILLSWITCH_BANNER = "AI assistant paused — connecting you to a person";

/** Polls the admin status so the kill-switch banner and caps stay current across tabs. */
export function useStatusPolling() {
  const { sessionId, setStatus } = useStore();
  useEffect(() => {
    let alive = true;
    const tick = () => api.status(sessionId).then((s) => alive && setStatus(s)).catch(() => undefined);
    tick();
    const id = setInterval(tick, 5000);
    return () => { alive = false; clearInterval(id); };
  }, [sessionId, setStatus]);
}

export function KillSwitchBanner() {
  const on = useStore((s) => s.status?.killswitch);
  if (!on) return null;
  return (
    <div role="alert" className="bg-rose-700 px-4 py-2 text-center text-sm font-semibold text-white">
      {KILLSWITCH_BANNER}
    </div>
  );
}

function citationLabel(field: string) {
  if (field.startsWith("tool:")) {
    const t = field.slice(5);
    return t === "check_stock" ? "store stock (simulated)" : t === "get_product" ? "product data" : humanize(t);
  }
  const base = field.replace(/\[\d+\]$/, "");
  const named: Record<string, string> = {
    "seo.faq": "FAQ", "governance.verified_claims": "verified claim", "governance.prohibited_claims": "claim rules",
    "governance.escalation_triggers": "escalation rules", "materials.composition_text": "materials",
  };
  return named[base] ?? humanize(base.replace(/^(performance|identity|governance|materials|fit_sizing)\./, ""));
}

function AssistantAnswer({ res }: { res: ChatResponse }) {
  const products = useStore((s) => s.products);
  const openTryon = useStore((s) => s.openTryon);
  const o = res.output;
  return (
    <div data-rule="gateway.post_checks"
         data-inspect={JSON.stringify({ turn_id: res.turn_id, cost_usd: res.cost_usd, retried: res.retried,
                                        guards: res.guards.filter((g) => g.verdict !== "pass") })}
         className="rounded-xl rounded-tl-sm bg-slate-100 p-3 text-sm text-slate-900">
      <p className="whitespace-pre-wrap">{o.answer}</p>
      {o.cited_fields.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1" aria-label="Sources">
          {o.cited_fields.map((c, i) => (
            <span key={i} className="rounded-full border border-slate-300 bg-white px-2 py-0.5 text-[11px] text-slate-600"
                  title={`${c.sku_id} · ${c.field}`}>
              {(products[c.sku_id]?.identity.product_name_clean ?? c.sku_id).replace(/^UA /, "")} · {citationLabel(c.field)}
            </span>
          ))}
        </div>
      )}
      {o.escalate && (
        <div className="mt-2 rounded-lg border border-amber-300 bg-amber-50 p-2 text-xs text-amber-950">
          <strong>Handing you over to {QUEUE_LABEL[o.escalate.queue]}.</strong>
          {res.ticket && <> Reference {res.ticket.ticket_id}.</>}
        </div>
      )}
      {res.ui_action?.type === "open_tryon" && (
        <button onClick={() => openTryon(res.ui_action!.sku_id, res.ui_action!.color_code)}
                data-rule="tools.generate_tryon"
                className="mt-2 block rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white">
          Open AI styling preview
        </button>
      )}
      <Link to={`/audit?turn=${res.turn_id}`} className="mt-2 inline-block text-[11px] text-slate-500 underline">
        Audit trail
      </Link>
    </div>
  );
}

export function AssistantPanel() {
  const { mode, assistantOpen, openAssistant, closeAssistant, assistantDraft, setDraft, chat, pushChat, sessionId,
          status, setStatus, cacheProducts, products } = useStore();
  const loc = useLocation();
  const contextSku = loc.pathname.match(/^\/product\/(UA-\d+)/)?.[1] ?? null;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  // Block body: scrollIntoView can return a Promise in current browsers, and an effect must not return one.
  useEffect(() => { endRef.current?.scrollIntoView({ block: "end" }); }, [chat.length, busy]);

  if (mode !== "turnaround") return null;
  const paused = !!status?.killswitch;
  const unavailable = status ? !status.assistant_available : false;

  async function send(override?: string) {
    const msg = (override ?? assistantDraft).trim();
    if (!msg || busy) return;
    pushChat({ role: "user", text: msg });
    setDraft("");
    setBusy(true);
    setError(null);
    try {
      const res = await api.chat(sessionId, msg, contextSku);
      const missing = [...new Set(res.output.cited_fields.map((c) => c.sku_id))].filter((s) => !products[s]);
      if (missing.length) Promise.all(missing.map((s) => api.product(s, "turnaround"))).then(cacheProducts).catch(() => undefined);
      pushChat({ role: "assistant", res });
      api.status(sessionId).then(setStatus).catch(() => undefined);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (!assistantOpen) {
    return (
      <button onClick={() => openAssistant()}
              className="fixed bottom-4 left-4 z-40 rounded-full bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white shadow-lg">
        Ask the assistant
      </button>
    );
  }
  return (
    <aside aria-label="Shopping assistant"
           className="fixed bottom-4 left-4 z-40 flex max-h-[70vh] w-[380px] flex-col rounded-2xl border border-slate-200 bg-white shadow-2xl">
      <header className="flex items-center justify-between border-b border-slate-100 px-4 py-2.5">
        <div>
          <h2 className="text-sm font-semibold">Shopping assistant</h2>
          <p className="text-[11px] text-slate-500">AI answers checked against product data before you see them.</p>
        </div>
        <button onClick={closeAssistant} aria-label="Close assistant" className="text-slate-400 hover:text-slate-700">✕</button>
      </header>
      <div className="flex-1 space-y-3 overflow-y-auto px-4 py-3">
        {chat.length === 0 && (
          <p className="text-xs text-slate-500">
            Ask about fit, materials, promo codes or how to get an item{contextSku ? " — I'll use the product you're viewing" : ""}.
          </p>
        )}
        {chat.map((m, i) => m.role === "user"
          ? <p key={i} className="ml-8 rounded-xl rounded-tr-sm bg-slate-900 p-3 text-sm text-white">{m.text}</p>
          : <AssistantAnswer key={i} res={m.res} />)}
        {busy && <p className="text-xs text-slate-500">Checking product data…</p>}
        {error && <p className="text-xs text-rose-700">{error === new ReplayMiss("").message
          ? "Replay mode: this question wasn't recorded. Pick a recorded question below." : "Something went wrong. Please try again."}</p>}
        {REPLAY && replayChatPrompts(contextSku).length > 0 && (
          <div className="space-y-1" data-rule="replay.chat_prompts">
            <p className="text-[11px] font-semibold text-indigo-800">Recorded questions{contextSku ? " for this product" : ""}:</p>
            {replayChatPrompts(contextSku).map((q) => (
              <button key={q} type="button" disabled={busy} onClick={() => send(q)}
                      className="block w-full rounded-lg border border-indigo-200 bg-indigo-50 px-2 py-1 text-left text-xs text-indigo-900">{q}</button>
            ))}
          </div>
        )}
        <div ref={endRef} />
      </div>
      <form onSubmit={(e) => { e.preventDefault(); send(); }} className="flex gap-2 border-t border-slate-100 p-3">
        <label htmlFor="assistant-input" className="sr-only">Message</label>
        <input id="assistant-input" value={assistantDraft} onChange={(e) => setDraft(e.target.value)}
               disabled={paused || unavailable || busy}
               placeholder={paused ? "Assistant paused" : unavailable ? "Assistant unavailable" : "Ask a question"}
               className="min-w-0 flex-1 rounded-lg border border-slate-300 px-3 py-1.5 text-sm disabled:bg-slate-100" />
        <button disabled={paused || unavailable || busy || !assistantDraft.trim()}
                className="rounded-lg bg-slate-900 px-3 py-1.5 text-sm font-semibold text-white disabled:bg-slate-300">
          Send
        </button>
      </form>
    </aside>
  );
}

/** Deterministic handoff buttons (fit specialist, notify-me) → /api/escalate. No AI involved. */
export function EscalateButton({ queue, reason, skuId, label, className }: {
  queue: Queue; reason: string; skuId: string; label: string; className: string;
}) {
  const sessionId = useStore((s) => s.sessionId);
  const [state, setState] = useState<{ ticket?: string; error?: boolean; busy?: boolean }>({});
  if (state.ticket) {
    return (
      <span role="status" className="text-sm font-medium text-emerald-800">
        Request sent to {QUEUE_LABEL[queue]}. Reference {state.ticket}.
      </span>
    );
  }
  return (
    <button
      disabled={state.busy}
      data-inspect={JSON.stringify({ endpoint: "/api/escalate", queue })}
      onClick={() => {
        setState({ busy: true });
        api.escalate(queue, reason, skuId, sessionId).then((t) => setState({ ticket: t.ticket_id }), () => setState({ error: true }));
      }}
      className={className}
    >
      {state.error ? "Try again" : label}
    </button>
  );
}
