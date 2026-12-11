"""LangGraph workflow: classify -> route to an agent -> (approval) -> done.

Agents are stubs for now; each will become its own sub-graph:
- document_agent: hybrid search + cited answer (next to build)
- site_report_agent: extract updates, merge, compare with plan, draft report
- material_agent: record movements, reconcile with app.tools.materials
"""

from __future__ import annotations

from typing import Any, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from app.agents.coordinator import RouteDecision, classify


class FlowState(TypedDict, total=False):
    message: str
    sender_role: str
    project_id: str
    route: dict[str, Any]
    reply: str
    needs_approval: bool
    approved: bool | None


def classify_node(state: FlowState, config) -> FlowState:
    chat_json = config.get("configurable", {}).get("chat_json")
    decision: RouteDecision = classify(
        state["message"], state.get("sender_role", "site_engineer"), chat_json
    )
    return {"route": decision.model_dump()}


def document_agent(state: FlowState) -> FlowState:
    return {
        "reply": "[document agent] Search and cited answers are not built yet.",
        "needs_approval": False,
    }


def site_report_agent(state: FlowState) -> FlowState:
    return {"reply": "[site report agent] Added to today's report draft.", "needs_approval": False}


def material_agent(state: FlowState) -> FlowState:
    return {"reply": "[material agent] Material entry recorded (stub).", "needs_approval": False}


def clarify_node(state: FlowState) -> FlowState:
    q = state["route"].get("clarifying_question") or "Could you say a bit more?"
    return {"reply": q, "needs_approval": False}


def other_node(state: FlowState) -> FlowState:
    return {
        "reply": "Hi! Ask about your drawings, send a site update, or log material.",
        "needs_approval": False,
    }


def approval_node(state: FlowState) -> FlowState:
    """Pauses the workflow until a person decides. Resume with Command(resume={"approved": bool})."""
    decision = interrupt({"type": "approval", "draft": state.get("reply")})
    return {"approved": bool(decision.get("approved"))}


def _route(state: FlowState) -> str:
    intent = state["route"]["intent"]
    return {
        "document_question": "document_agent",
        "site_update": "site_report_agent",
        "material_entry": "material_agent",
        "material_query": "material_agent",
        "unclear": "clarify",
        "approval_reply": "other",
        "other": "other",
    }[intent]


def _after_agent(state: FlowState) -> str:
    return "approval" if state.get("needs_approval") else END


def build_graph(checkpointer=None):
    g = StateGraph(FlowState)
    g.add_node("classify", classify_node)
    g.add_node("document_agent", document_agent)
    g.add_node("site_report_agent", site_report_agent)
    g.add_node("material_agent", material_agent)
    g.add_node("clarify", clarify_node)
    g.add_node("other", other_node)
    g.add_node("approval", approval_node)

    g.add_edge(START, "classify")
    g.add_conditional_edges("classify", _route)
    for agent in ("document_agent", "site_report_agent", "material_agent"):
        g.add_conditional_edges(agent, _after_agent)
    g.add_edge("clarify", END)
    g.add_edge("other", END)
    g.add_edge("approval", END)
    # Dev: in-memory checkpoints. Production: langgraph-checkpoint-postgres.
    return g.compile(checkpointer=checkpointer or MemorySaver())
