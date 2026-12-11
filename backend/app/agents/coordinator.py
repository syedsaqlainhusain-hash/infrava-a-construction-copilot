"""Coordinator: classifies an incoming message and decides which agent handles it."""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from app.agents.prompts import ROUTER_PROMPT_V1

Intent = Literal[
    "document_question",
    "site_update",
    "material_entry",
    "material_query",
    "approval_reply",
    "other",
    "unclear",
]

CONFIDENCE_THRESHOLD = 0.7


class RouteDecision(BaseModel):
    intent: Intent
    language: str = ""
    summary_en: str = ""
    confidence: float = Field(ge=0.0, le=1.0)
    clarifying_question: str | None = None


ChatJson = Callable[..., dict]


def classify(message: str, sender_role: str, chat_json: ChatJson | None = None) -> RouteDecision:
    """Classify one message. `chat_json` is injectable for tests."""
    if chat_json is None:
        from app.llm import chat_json as _chat_json

        chat_json = _chat_json

    raw = chat_json(
        "router",
        [
            {"role": "system", "content": ROUTER_PROMPT_V1},
            {
                "role": "user",
                "content": f'<sender role="{sender_role}"/>\n<message>\n{message}\n</message>',
            },
        ],
    )
    try:
        decision = RouteDecision.model_validate(raw)
    except ValidationError:
        return RouteDecision(
            intent="unclear",
            confidence=0.0,
            clarifying_question="Sorry, I didn't understand. Is this a question, a site update or a material entry?",
        )

    # Enforce the threshold in code, whatever the model said.
    if decision.confidence < CONFIDENCE_THRESHOLD and decision.intent != "unclear":
        decision.intent = "unclear"
        decision.clarifying_question = decision.clarifying_question or (
            "Is this a question, a site update or a material entry?"
        )
    return decision
