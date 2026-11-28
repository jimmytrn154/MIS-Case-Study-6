"""Live OpenAI tests. Skipped without a key; excluded by default (pytest.ini). Run: pytest -m live

The first test confirms Structured Outputs actually work with the configured chat model, because the
models overview page does not state it (repo owner, 2026-11-29). If it fails, stop M3 and report.
"""
import json
import os

import pytest

from backend import config

pytestmark = [pytest.mark.live,
              pytest.mark.skipif(not os.getenv("OPENAI_API_KEY"), reason="no OPENAI_API_KEY")]

SCHEMA = {
    "type": "object",
    "properties": {
        "colour": {"type": "string", "enum": ["red", "green", "blue"]},
        "count": {"type": "integer"},
        "note": {"type": ["string", "null"]},
    },
    "required": ["colour", "count", "note"],
    "additionalProperties": False,
}


def test_01_structured_outputs_work_with_chat_model():
    from backend.llm import OpenAIClient
    client = OpenAIClient()
    assert client.model == config.OPENAI_CHAT_MODEL == "gpt-6.2-sol"
    r = client.respond(
        instructions="Answer with JSON only.",
        input_items=[{"role": "user", "content": "Pick the colour of a clear daytime sky and count to 3."}],
        tools=[],
        text_format={"type": "json_schema", "name": "probe", "schema": SCHEMA, "strict": True},
    )
    assert r.status == "completed", r.incomplete_reason
    data = json.loads(r.output_text)
    assert set(data) == {"colour", "count", "note"}
    assert data["colour"] in {"red", "green", "blue"} and isinstance(data["count"], int)
    assert r.cost_usd > 0 and r.usage["input_tokens"] > 0
    print(f"\nstructured-output probe: model={r.model} usage={r.usage} cost=${r.cost_usd:.6f}")


def test_02_moderation_model():
    from backend.llm import OpenAIClient
    m = OpenAIClient().moderate("Is this jacket water-resistant?")
    assert m.flagged is False and m.model == "omni-moderation-latest"


def test_03_full_guarded_turn_scenario7():
    """Scenario 7: 'Is the Swacket waterproof?' through gateway + tools with the real model."""
    from backend import agent, audit
    from backend.llm import OpenAIClient
    r = agent.run_turn(OpenAIClient(), session_id="live-test-session", message="Is the Swacket waterproof?",
                       context_sku="UA-1375127")
    out = r["output"]
    print(f"\nanswer: {out['answer']}\ncited: {out['cited_fields']}\ncost=${r['cost_usd']:.5f} retried={r['retried']}")
    text = out["answer"].lower()
    assert "not waterproof" in text or out["escalate"] is not None
    assert "UA-1375127" in out["skus"] or out["escalate"] is not None
    kinds = [e["kind"] for e in audit.turn_events(r["turn_id"])]
    assert kinds[0] == "user_msg" and kinds[-1] == "final" and "model_call" in kinds
    assert r["cost_usd"] > 0


def test_04_structured_outputs_work_with_nl_search_model():
    """M6 gate: gpt-6-luna must honour a strict JSON schema before NL search is built on it."""
    from backend import constants as C
    from backend.llm import OpenAIClient
    client = OpenAIClient(model=config.OPENAI_NL_SEARCH_MODEL, reasoning_effort=C.NL_REASONING_EFFORT,
                          max_output_tokens=C.NL_MAX_OUTPUT_TOKENS)
    assert client.model == "gpt-6-luna"
    r = client.respond(
        instructions="Answer with JSON only.",
        input_items=[{"role": "user", "content": "Pick the colour of a clear daytime sky and count to 3."}],
        tools=[], text_format={"type": "json_schema", "name": "probe", "schema": SCHEMA, "strict": True},
    )
    assert r.status == "completed", r.incomplete_reason
    data = json.loads(r.output_text)
    assert set(data) == {"colour", "count", "note"} and data["colour"] in {"red", "green", "blue"}
    print(f"\nluna structured-output probe: model={r.model} usage={r.usage} cost=${r.cost_usd:.6f}")
