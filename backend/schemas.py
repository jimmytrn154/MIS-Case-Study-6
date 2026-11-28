"""Pydantic models + strict JSON schemas for the agent output contract (CLAUDE.md §5.5, docs/agent_interface.md)."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

Queue = Literal["fit_specialist", "merchandising", "customer_service"]


class CitedField(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sku_id: str
    field: str


class Escalate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    queue: Queue
    reason: str


class AgentOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: str = Field(min_length=1)
    cited_fields: list[CitedField]
    skus: list[str]
    confidence: float = Field(ge=0.0, le=1.0)
    escalate: Optional[Escalate]


# Strict JSON schema for Structured Outputs (all keys required; nullable instead of optional).
AGENT_OUTPUT_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string", "description": "Shopper-facing answer. No prices or numbers unless quoted from a tool result in this turn."},
        "cited_fields": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "sku_id": {"type": "string"},
                    "field": {"type": "string", "description": "PIM field path (e.g. seo.faq[0], performance.water_protection) or tool:<tool_name>"},
                },
                "required": ["sku_id", "field"],
                "additionalProperties": False,
            },
        },
        "skus": {"type": "array", "items": {"type": "string"}},
        "confidence": {"type": "number"},
        "escalate": {
            "anyOf": [
                {"type": "null"},
                {
                    "type": "object",
                    "properties": {
                        "queue": {"type": "string", "enum": ["fit_specialist", "merchandising", "customer_service"]},
                        "reason": {"type": "string"},
                    },
                    "required": ["queue", "reason"],
                    "additionalProperties": False,
                },
            ]
        },
    },
    "required": ["answer", "cited_fields", "skus", "confidence", "escalate"],
    "additionalProperties": False,
}

AGENT_TEXT_FORMAT = {"type": "json_schema", "name": "agent_output", "schema": AGENT_OUTPUT_JSON_SCHEMA, "strict": True}
