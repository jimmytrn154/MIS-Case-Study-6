"""Shopping assistant loop (CLAUDE.md §5.6): Responses API + tools, max 4 tool rounds, every step audited.

The gateway wraps the loop: pre-checks before any model call, post-checks on the final JSON, one retry with
the failure reasons, then a safe template plus escalation. Cost caps are checked before every model call.
"""
from __future__ import annotations

import json
from typing import Optional

from backend import adapter, audit, gateway, tools
from backend import constants as C
from backend.config import PROMPTS_DIR, cost_cap_override
from backend.llm import LLMClient
from backend.schemas import AGENT_TEXT_FORMAT

_PROMPT_CACHE: dict[str, str] = {}


def load_prompt(force: bool = False) -> str:
    if force or "agent" not in _PROMPT_CACHE:
        _PROMPT_CACHE["agent"] = (PROMPTS_DIR / "agent_prompt.md").read_text(encoding="utf-8")
    return _PROMPT_CACHE["agent"]


def _cap_reached(session_id: str, turn_cost: float) -> Optional[str]:
    if cost_cap_override():
        return None
    if audit.session_spend(session_id) + turn_cost >= C.CHAT_COST_CAP_SESSION_USD:
        return "session"
    if audit.daily_chat_spend() + turn_cost >= C.CHAT_COST_CAP_DAILY_USD:
        return "daily"
    return None


def run_turn(llm: LLMClient, *, session_id: str, message: str, context_sku: Optional[str] = None,
             mode: str = "turnaround") -> dict:
    turn_id = audit.new_id("turn_")
    log = lambda kind, payload, **kw: audit.log_event(kind, payload, turn_id=turn_id, session_id=session_id,
                                                        mode=mode, **kw)
    cat = adapter.get_catalog()
    context_sku = context_sku if context_sku in cat else None

    pre = gateway.pre_checks(message, session_id, llm.moderate)
    log("user_msg", {"text": pre.masked_text if pre.masked_text else gateway.mask_pii(message)[0],
                     "context_sku": context_sku})
    for v in pre.verdicts:
        log("guard", {**v, "stage": "pre"})
    audit.count_turn(session_id)
    if not pre.proceed:
        return _finish(log, turn_id, session_id, pre.stop_output, pre.verdicts, 0.0, replaced=None)

    instructions = load_prompt() + ("\n\n" + gateway.INJECTION_REMINDER if pre.injection_flags else "")
    items: list[dict] = []
    for h in audit.session_history(session_id, C.CHAT_HISTORY_TURNS):
        items.append({"role": "user", "content": h["user"]})
        items.append({"role": "assistant", "content": h["assistant"]})
    if context_sku:
        items.append({"role": "developer", "content":
                      f"The shopper is viewing {context_sku} ({cat[context_sku]['identity']['product_name_clean']})."})
    items.append({"role": "user", "content": pre.masked_text})

    ctx = tools.ToolContext(session_id=session_id, turn_id=turn_id, context_sku=context_sku)
    turn_cost = 0.0
    tool_rounds = 0
    retries = 0
    all_verdicts = list(pre.verdicts)
    first_failed_text: Optional[str] = None

    while True:
        cap = _cap_reached(session_id, turn_cost)
        if cap:
            v = gateway.verdict("cost_cap", "block", f"{cap} chat cost cap reached mid-turn")
            log("guard", {**v, "stage": "pre"})
            out = {"answer": gateway.COST_CAP_MESSAGE, "cited_fields": [], "skus": [], "confidence": 1.0,
                   "escalate": {"queue": "customer_service", "reason": f"{cap} cost cap reached"}}
            return _finish(log, turn_id, session_id, out, all_verdicts + [v], turn_cost, replaced=first_failed_text)

        tool_choice = "auto" if tool_rounds < C.MAX_TOOL_ROUNDS else "none"
        res = llm.respond(instructions=instructions, input_items=items, tools=tools.TOOL_SPECS,
                          text_format=AGENT_TEXT_FORMAT, tool_choice=tool_choice)
        turn_cost += res.cost_usd
        log("model_call", {"model": res.model, "usage": res.usage, "tool_choice": tool_choice,
                           "function_calls": [c.name for c in res.function_calls], "status": res.status,
                           "incomplete_reason": res.incomplete_reason},
            cost_usd=res.cost_usd, latency_ms=res.latency_ms)
        audit.add_chat_spend(session_id, res.cost_usd)
        items.extend(res.output_items)

        if res.function_calls:
            tool_rounds += 1
            for call in res.function_calls:
                log("tool_call", {"name": call.name, "arguments": call.arguments, "round": tool_rounds})
                result = tools.execute(call.name, call.arguments, ctx)
                log("tool_result", {"name": call.name, "result": result})
                items.append({"type": "function_call_output", "call_id": call.call_id,
                              "output": json.dumps(result, default=str)})
            continue

        post = gateway.post_checks(res.output_text, ctx.called)
        for v in post.verdicts:
            log("guard", {**v, "stage": "post", "attempt": retries + 1})
        all_verdicts += post.verdicts
        if post.ok:
            return _finish(log, turn_id, session_id, post.output.model_dump(), all_verdicts, turn_cost,
                           replaced=first_failed_text)
        if first_failed_text is None:
            first_failed_text = res.output_text
        if retries < C.GATEWAY_MAX_RETRIES:
            retries += 1
            items.append({"role": "developer", "content": gateway.retry_instruction(post.failures)})
            continue
        safe = gateway.safe_output(post.failures, post.output)
        ticket = audit.create_ticket(safe["escalate"]["queue"], safe["escalate"]["reason"], source="gateway",
                                     sku_id=context_sku, session_id=session_id, turn_id=turn_id)
        return _finish(log, turn_id, session_id, safe, all_verdicts, turn_cost, replaced=first_failed_text,
                       ticket=ticket)


def _finish(log, turn_id, session_id, output: dict, verdicts: list[dict], cost: float, *,
            replaced: Optional[str], ticket: Optional[dict] = None) -> dict:
    blocked = any(v["verdict"] == "block" for v in verdicts)
    esc = output.get("escalate")
    if esc and ticket is None:
        # One ticket per escalated turn: reuse the one the escalate tool created, else open it here.
        existing = [e for e in audit.turn_events(turn_id) if e["kind"] == "escalation"]
        ticket = ({"ticket_id": existing[-1]["payload"]["ticket_id"], "queue": existing[-1]["payload"]["queue"]}
                  if existing else audit.create_ticket(esc["queue"], esc["reason"], source="agent_output",
                                                      session_id=session_id, turn_id=turn_id))
    # generate_tryon (§7): if the tool said the shopper may try the product on, ask the UI to open the consent window.
    ui_action = None
    for e in audit.turn_events(turn_id):
        if e["kind"] == "tool_result" and e["payload"].get("name") == "generate_tryon":
            r = e["payload"].get("result") or {}
            if r.get("action") == "open_tryon":
                ui_action = {"type": "open_tryon", "sku_id": r["sku_id"], "color_code": r.get("color_code")}
    log("final", {"output": output, "ui_action": ui_action, "blocked_then_replaced": replaced is not None and output["answer"] == gateway.SAFE_ANSWER,
                  "original_text": replaced, "ticket": ticket, "turn_cost_usd": round(cost, 6)})
    return {"turn_id": turn_id, "output": output, "ui_action": ui_action, "guards": verdicts, "any_block": blocked,
            "retried": replaced is not None, "ticket": ticket, "cost_usd": round(cost, 6),
            "caps": gateway.cost_cap_status(session_id), "killswitch": audit.killswitch_on()}
