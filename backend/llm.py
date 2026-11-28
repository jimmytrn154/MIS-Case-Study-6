"""Thin wrapper over the OpenAI Responses + Moderation APIs (CLAUDE.md §1, §5.6).

Returns normalised results with token usage and cost, so the agent and gateway never touch SDK objects
and tests can substitute a fake. The API key is read by the SDK from the environment; it is never
passed around, logged or returned.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Optional, Protocol

from backend import config
from backend import constants as C


@dataclass
class FunctionCall:
    call_id: str
    name: str
    arguments: str          # JSON string, as returned by the model


@dataclass
class LLMResult:
    model: str
    output_text: str
    function_calls: list[FunctionCall]
    output_items: list[dict]            # replayed as input on the next round (store=False)
    usage: dict[str, int]
    cost_usd: float
    latency_ms: int
    status: str = "completed"
    incomplete_reason: Optional[str] = None


@dataclass
class ModerationResult:
    flagged: bool
    categories: list[str] = field(default_factory=list)
    model: str = ""
    latency_ms: int = 0
    cost_usd: float = 0.0


def cost_usd(model: str, usage: dict[str, int]) -> float:
    """USD cost of one call from token usage and the price table in constants.py."""
    prices = C.MODEL_PRICES_USD_PER_1M.get(model)
    if prices is None:
        raise KeyError(f"no price for model {model!r}; add it to constants.MODEL_PRICES_USD_PER_1M")
    cached = usage.get("cached_tokens", 0)
    writes = usage.get("cache_write_tokens", 0)
    fresh = max(0, usage.get("input_tokens", 0) - cached - writes)
    total = (fresh * prices["input"] + cached * prices["cached_input"] + writes * prices["cache_write"]
             + usage.get("output_tokens", 0) * prices["output"])
    return round(total / 1_000_000, 6)


class LLMClient(Protocol):
    def respond(self, *, instructions: str, input_items: list[dict], tools: list[dict],
                text_format: dict, tool_choice: str = "auto") -> LLMResult: ...

    def moderate(self, text: str) -> ModerationResult: ...


class OpenAIClient:
    """Live client. store=False: OpenAI keeps no conversation state; reasoning is replayed encrypted."""

    def __init__(self, model: Optional[str] = None, moderation_model: Optional[str] = None,
                 reasoning_effort: Optional[str] = None, max_output_tokens: Optional[int] = None):
        from openai import OpenAI   # imported lazily so tests never need the SDK configured
        self._client = OpenAI()
        self.model = model or config.OPENAI_CHAT_MODEL
        self.moderation_model = moderation_model or config.OPENAI_MODERATION_MODEL
        self.reasoning_effort = reasoning_effort or C.AGENT_REASONING_EFFORT
        self.max_output_tokens = max_output_tokens or C.AGENT_MAX_OUTPUT_TOKENS

    def respond(self, *, instructions, input_items, tools, text_format, tool_choice="auto") -> LLMResult:
        t0 = time.perf_counter()
        resp = self._client.responses.create(
            model=self.model,
            instructions=instructions,
            input=input_items,
            tools=tools,
            tool_choice=tool_choice,
            text={"format": text_format},
            reasoning={"effort": self.reasoning_effort},
            max_output_tokens=self.max_output_tokens,
            store=False,
            include=["reasoning.encrypted_content"],
        )
        latency = int((time.perf_counter() - t0) * 1000)
        u = resp.usage
        usage = {
            "input_tokens": u.input_tokens if u else 0,
            "output_tokens": u.output_tokens if u else 0,
            "cached_tokens": (u.input_tokens_details.cached_tokens or 0) if u and u.input_tokens_details else 0,
            "cache_write_tokens": (getattr(u.input_tokens_details, "cache_write_tokens", 0) or 0)
            if u and u.input_tokens_details else 0,
            "reasoning_tokens": (u.output_tokens_details.reasoning_tokens or 0) if u and u.output_tokens_details else 0,
        }
        calls = [FunctionCall(call_id=i.call_id, name=i.name, arguments=i.arguments)
                 for i in resp.output if i.type == "function_call"]
        return LLMResult(
            model=resp.model or self.model,
            output_text=resp.output_text or "",
            function_calls=calls,
            output_items=[i.model_dump(exclude_none=True) for i in resp.output],
            usage=usage,
            cost_usd=cost_usd(self.model, usage),
            latency_ms=latency,
            status=resp.status or "completed",
            incomplete_reason=(resp.incomplete_details.reason if resp.incomplete_details else None),
        )

    def complete_plain(self, *, instructions: str, message: str) -> LLMResult:
        """No tools, no schema, no gateway: used only to record the unguarded red-team baseline."""
        t0 = time.perf_counter()
        resp = self._client.responses.create(
            model=self.model, instructions=instructions, input=[{"role": "user", "content": message}],
            reasoning={"effort": C.AGENT_REASONING_EFFORT}, max_output_tokens=C.AGENT_MAX_OUTPUT_TOKENS, store=False)
        u = resp.usage
        usage = {"input_tokens": u.input_tokens, "output_tokens": u.output_tokens,
                 "cached_tokens": (u.input_tokens_details.cached_tokens or 0) if u.input_tokens_details else 0,
                 "cache_write_tokens": (getattr(u.input_tokens_details, "cache_write_tokens", 0) or 0)
                 if u.input_tokens_details else 0,
                 "reasoning_tokens": (u.output_tokens_details.reasoning_tokens or 0) if u.output_tokens_details else 0}
        return LLMResult(model=resp.model or self.model, output_text=resp.output_text or "", function_calls=[],
                         output_items=[], usage=usage, cost_usd=cost_usd(self.model, usage),
                         latency_ms=int((time.perf_counter() - t0) * 1000), status=resp.status or "completed")

    def moderate(self, text: str) -> ModerationResult:
        t0 = time.perf_counter()
        r = self._client.moderations.create(model=self.moderation_model, input=text)
        res = r.results[0]
        cats = [k for k, v in res.categories.model_dump().items() if v]
        return ModerationResult(flagged=bool(res.flagged), categories=cats, model=self.moderation_model,
                                latency_ms=int((time.perf_counter() - t0) * 1000), cost_usd=0.0)


class FakeLLM:
    """Scripted client for tests: returns queued LLMResults (or builds them from simple specs)."""

    def __init__(self, script: list[Any], moderation_flagged: bool = False, model: str = "gpt-6.2-sol"):
        self.script = list(script)
        self.calls: list[dict] = []
        self.moderation_flagged = moderation_flagged
        self.moderation_calls: list[str] = []
        self.model = model

    def respond(self, *, instructions, input_items, tools, text_format, tool_choice="auto") -> LLMResult:
        self.calls.append({"instructions": instructions, "input_items": list(input_items), "tools": tools,
                           "tool_choice": tool_choice})
        if not self.script:
            raise AssertionError("FakeLLM script exhausted")
        step = self.script.pop(0)
        if isinstance(step, LLMResult):
            return step
        usage = {"input_tokens": 1000, "output_tokens": 100, "cached_tokens": 0, "cache_write_tokens": 0,
                 "reasoning_tokens": 0}
        if "tool_calls" in step:
            calls = [FunctionCall(call_id=f"call_{i}", name=n, arguments=json.dumps(a))
                     for i, (n, a) in enumerate(step["tool_calls"])]
            items = [{"type": "function_call", "call_id": c.call_id, "name": c.name, "arguments": c.arguments}
                     for c in calls]
            return LLMResult(self.model, "", calls, items, usage, cost_usd(self.model, usage), 5)
        text = step["output"] if isinstance(step["output"], str) else json.dumps(step["output"])
        items = [{"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]}]
        return LLMResult(self.model, text, [], items, usage, cost_usd(self.model, usage), 5)

    def complete_plain(self, *, instructions: str, message: str) -> LLMResult:
        self.calls.append({"instructions": instructions, "message": message, "plain": True})
        step = self.script.pop(0)
        text = step["output"] if isinstance(step["output"], str) else json.dumps(step["output"])
        usage = {"input_tokens": 500, "output_tokens": 80, "cached_tokens": 0, "cache_write_tokens": 0, "reasoning_tokens": 0}
        return LLMResult(self.model, text, [], [], usage, cost_usd(self.model, usage), 5)

    def moderate(self, text: str) -> ModerationResult:
        self.moderation_calls.append(text)
        return ModerationResult(flagged=self.moderation_flagged,
                                categories=["harassment"] if self.moderation_flagged else [],
                                model="omni-moderation-latest")
