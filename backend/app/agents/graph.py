"""LangGraph workflow: classify -> route to an agent -> (approval) -> done.

document_agent is real: it searches the project's documents and returns a
cited answer. The other two are still stubs:
- site_report_agent: extract updates, merge, compare with plan, draft report
- material_agent: record movements, reconcile with app.tools.materials

Every node reads company_id from the state, never from the message. The caller
puts it there from the signed token, so a workflow cannot be talked into
acting for another company by what someone types.
"""

from __future__ import annotations

import logging
from typing import Any, TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from app.agents.coordinator import RouteDecision, classify
from app.agents.documents import answer_question

log = logging.getLogger(__name__)

# The router reports a language code; the answer prompt wants a name.
LANGUAGE_NAMES = {
    "hi": "Hindi",
    "en": "English",
    "hinglish": "Hinglish (Hindi written in Latin script)",
    "mr": "Marathi",
}

NO_PROJECT = "Tell me which project this is about and I can look it up in its documents."


class FlowState(TypedDict, total=False):
    message: str
    sender_role: str
    company_id: str
    project_id: str
    project_name: str
    route: dict[str, Any]
    reply: str
    citations: list[dict[str, Any]]
    needs_approval: bool
    approved: bool | None


def classify_node(state: FlowState, config) -> FlowState:
    chat_json = config.get("configurable", {}).get("chat_json")
    decision: RouteDecision = classify(
        state["message"], state.get("sender_role", "site_engineer"), chat_json
    )
    return {"route": decision.model_dump()}


def document_agent(state: FlowState, config) -> FlowState:
    """Answer from the project's documents, with citations."""
    company_id = state.get("company_id")
    project_id = state.get("project_id")
    if not company_id or not project_id:
        # Without a project there is nothing to search, and answering from
        # the model's own knowledge is exactly what rule 2 forbids.
        return {"reply": NO_PROJECT, "citations": [], "needs_approval": False}

    route = state.get("route") or {}
    language = LANGUAGE_NAMES.get((route.get("language") or "en").lower(), "English")

    answer = answer_question(
        UUID(company_id),
        UUID(project_id),
        state["message"],
        project_name=state.get("project_name") or "this project",
        language=language,
        chat_json=config.get("configurable", {}).get("chat_json"),
    )

    reply = answer.text
    if answer.citations:
        # The citation travels with the answer, including over WhatsApp, where
        # there is no interface to click through to a source.
        reply += "\n\nSources: " + "; ".join(c.text() for c in answer.citations)

    return {
        "reply": reply,
        "citations": [
            {
                "document": c.document,
                "revision": c.revision,
                "page": c.page,
                "clause": c.clause,
                "text": c.text(),
            }
            for c in answer.citations
        ],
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


_checkpointer = None
_checkpointer_pool = None


def close_checkpointer() -> None:
    """Release the checkpointer's pool. For tests and a clean shutdown."""
    global _checkpointer, _checkpointer_pool
    if _checkpointer_pool is not None:
        _checkpointer_pool.close()
        _checkpointer_pool = None
    _checkpointer = None


def default_checkpointer():
    """Checkpoints in Postgres, so a paused approval survives a restart.

    Rule 3 says nothing is sent until a person approves it. An in-memory
    checkpointer makes that promise only until the next deploy: every workflow
    waiting for an engineer is silently lost, and the draft report it was
    holding goes with it. Nobody is told -- which is worse than an error.

    Falls back to memory when no database is reachable, so unit tests and the
    endpoints that need no storage keep working. The fallback logs loudly:
    it is correct for a test and wrong for a server.
    """
    global _checkpointer, _checkpointer_pool
    if _checkpointer is not None:
        return _checkpointer

    from app.db.session import database_ready

    if database_ready():
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool

        from app.config import get_settings

        # A pool of its own, in autocommit mode. The application's pool runs
        # every statement inside a transaction, because that is what scopes
        # `app.company_id` for row-level security -- but the checkpointer's
        # setup builds indexes CONCURRENTLY, which cannot run in one. Sharing
        # the pool would also mean the library's own transactions interleaved
        # with request transactions.
        pool = ConnectionPool(
            get_settings().database_url,
            min_size=1,
            max_size=5,
            open=True,
            kwargs={"autocommit": True, "row_factory": dict_row},
        )
        saver = PostgresSaver(pool)
        saver.setup()  # creates its own tables; idempotent
        _checkpointer_pool = pool
        _checkpointer = saver
    else:
        from langgraph.checkpoint.memory import MemorySaver

        log.warning(
            "no database: workflow checkpoints are in memory and will be lost "
            "on restart, including anything waiting for approval"
        )
        _checkpointer = MemorySaver()
    return _checkpointer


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
    return g.compile(checkpointer=checkpointer or default_checkpointer())
