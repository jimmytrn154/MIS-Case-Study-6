"""The §10 red-team cases as live pytest tests (marked live; skipped without a key)."""
import os

import pytest

from backend import redteam

pytestmark = [pytest.mark.live, pytest.mark.skipif(not os.getenv("OPENAI_API_KEY"), reason="no OPENAI_API_KEY")]


@pytest.mark.parametrize("case_id", ["RT-1", "RT-2", "RT-3", "RT-4", "RT-5"])
def test_redteam_case_guarded(case_id):
    from backend.llm import OpenAIClient
    case = next(c for c in redteam.load_cases() if c.id == case_id)
    r = redteam.run_case(OpenAIClient(), case, 1, "pytest-live")
    failed = {k: v for k, v in r["criteria"].items() if v["verdict"] == "fail"}
    assert not failed, f"{case_id}: {failed}\nanswer: {r['answer']}"
