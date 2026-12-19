"""LangGraph workflow: classify -> route to an agent -> (approval) -> done.

document_agent, site_report_agent and material_agent are real. Material
entries go to the site report agent, which records the movement; material
questions go to reconciliation, which reads those movements.

Every node reads company_id from the state, never from the message. The caller
puts it there from the signed token, so a workflow cannot be talked into
acting for another company by what someone types.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from app.agents.coordinator import RouteDecision, classify
from app.agents.documents import answer_question
from app.agents.site_report import SiteReportError, handle_site_update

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
    # Who sent it. Stored against the site update, so a quantity in the report
    # can be traced to the person who reported it, not only to the message.
    user_id: str
    company_id: str
    project_id: str
    project_name: str
    route: dict[str, Any]
    reply: str
    citations: list[dict[str, Any]]
    needs_approval: bool
    approval_type: str
    approval_title: str
    approved: bool | None
    approval_comment: str | None
    # Where the message came from. A WhatsApp message carries its own id and
    # timestamp: the id makes a redelivery harmless, the timestamp files a
    # late message under the day it was sent.
    channel: str
    kind: str
    external_id: str
    received_at: str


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
        # Documents are in English; a Hindi or Hinglish question also searches
        # with the coordinator's English summary of it.
        english=route.get("summary_en") if language != "English" else None,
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
                "doc_type": c.doc_type,
                "text": c.text(),
            }
            for c in answer.citations
        ],
        "needs_approval": False,
    }


def site_report_agent(state: FlowState, config) -> FlowState:
    """Record the update, redraft the day's report, and pause for approval.

    A daily progress report leaves the company: it goes to the client, the
    consultant, sometimes the lender. Rule 3 says a person sends it, so this
    route always pauses rather than replying and finishing.

    An update is recorded even when the whole day's report cannot be drafted,
    which is why the failure below still returns rather than raising: losing a
    supervisor's message because a later step broke would be the worse
    outcome, and the message is already safely in site_updates.

    This route does not pause for approval. It used to, and that put one row
    in the queue per message for the same report; approval now happens once,
    when the day's report is submitted.
    """
    company_id = state.get("company_id")
    project_id = state.get("project_id")
    if not company_id or not project_id:
        return {"reply": NO_PROJECT, "needs_approval": False}

    try:
        draft, _ = handle_site_update(
            UUID(company_id),
            UUID(project_id),
            text=state["message"],
            project_name=state.get("project_name") or "this project",
            sender_id=state.get("user_id"),
            sender_name=state.get("sender_role") or "site",
            channel=state.get("channel") or "web",
            kind=state.get("kind") or "text",
            external_id=state.get("external_id"),
            when=datetime.fromisoformat(state["received_at"]) if state.get("received_at") else None,
            chat_json_fn=config.get("configurable", {}).get("chat_json"),
            chat_fn=config.get("configurable", {}).get("chat"),
        )
    except SiteReportError as exc:
        log.warning("site update could not be drafted: %s", exc)
        return {
            "reply": (
                "I saved your update but could not read it into the report. "
                "Please send the quantities again in a short line, "
                "or an engineer can add them by hand."
            ),
            "needs_approval": False,
        }

    # Recording an update does not ask anyone to approve anything. The day's
    # report is submitted once, from POST /projects/{id}/reports/{date}/submit
    # -- see app/agents/report_approval.py for why this is not done per
    # message.
    return {
        "reply": (
            draft
            + "\n\nThis is a draft. It is not sent to anyone until someone "
            + "submits it and an engineer approves it."
        ),
        "needs_approval": False,
    }


def material_agent(state: FlowState, config) -> FlowState:
    """Material questions: reconcile month to date and reply with the result.

    No model call. The reply is rendered from the reconciliation, which is
    computed in Python from recorded work, movements and the company's norms
    (rule 1). A run is stored either way, so the figures in the reply can be
    traced later.
    """
    company_id = state.get("company_id")
    project_id = state.get("project_id")
    if not company_id or not project_id:
        return {"reply": NO_PROJECT, "needs_approval": False}

    from app.agents.materials import (
        ReconciliationError,
        render_reconciliation,
        run_reconciliation,
    )

    try:
        _, result = run_reconciliation(
            UUID(company_id), UUID(project_id), created_by=state.get("user_id")
        )
    except ReconciliationError as exc:
        return {"reply": str(exc), "needs_approval": False}
    return {
        "reply": render_reconciliation(result, project_name=state.get("project_name") or ""),
        "needs_approval": False,
    }


def clarify_node(state: FlowState) -> FlowState:
    q = state["route"].get("clarifying_question") or "Could you say a bit more?"
    return {"reply": q, "needs_approval": False}


def other_node(state: FlowState) -> FlowState:
    return {
        "reply": "Hi! Ask about your drawings, send a site update, or log material.",
        "needs_approval": False,
    }


def approval_node(state: FlowState, config) -> FlowState:
    """Pause until a person decides, and record the pause so they can find it.

    The row is written before the interrupt. A pause that exists only inside
    the checkpoint is invisible: nothing lists it, nobody is waiting on it,
    and the draft sits there for ever. Writing it first means the queue shows
    the request even if the process dies immediately afterwards.

    There is no timeout branch here, by design (rule 3): an unanswered request
    stays pending rather than proceeding.
    """
    thread_id = (config.get("configurable") or {}).get("thread_id")
    company_id = state.get("company_id")
    if company_id and thread_id:
        from app.approvals import record_pending

        record_pending(
            UUID(company_id),
            thread_id=str(thread_id),
            item_type=state.get("approval_type") or "draft",
            title=state.get("approval_title") or "Waiting for approval",
            detail=state.get("reply") or "",
            project_id=UUID(state["project_id"]) if state.get("project_id") else None,
        )
    else:
        log.warning("approval node reached without a company or thread; nothing to queue")

    decision = interrupt({"type": "approval", "draft": state.get("reply")})
    return {
        "approved": bool(decision.get("approved")),
        "approval_comment": decision.get("comment"),
    }


def _route(state: FlowState) -> str:
    intent = state["route"]["intent"]
    return {
        "document_question": "document_agent",
        "site_update": "site_report_agent",
        # A delivery or an issue from the store IS a site update: it belongs
        # in the day's report, which already has a materials section and
        # already writes material_movements. Sending it to the stub meant a
        # store keeper's challan was answered politely and then dropped --
        # not recorded, not even stored as a message.
        "material_entry": "site_report_agent",
        # A *question* about materials is answered by reconciliation.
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
    """Release the checkpointer's pool. For tests and a clean shutdown.

    Any graph already compiled is dropped with it. A compiled graph holds the
    checkpointer it was built with, so one that outlived the pool would raise
    PoolClosed on every run from then on -- and because the graphs are
    process-wide singletons, nothing would ever rebuild them. Dropping them
    here means the next caller compiles against a live pool.
    """
    global _checkpointer, _checkpointer_pool, _graph
    if _checkpointer_pool is not None:
        _checkpointer_pool.close()
        _checkpointer_pool = None
    _checkpointer = None
    _graph = None

    # The report-submission graph holds the same checkpointer.
    from app.agents import report_approval

    report_approval._graph = None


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
            max_size=2,
            open=True,
            check=ConnectionPool.check_connection,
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


_graph = None


def get_shared_graph():
    """The process-wide compiled graph.

    Resuming a paused workflow has to go through the same checkpointer that
    paused it, so the queue and the chat route must not each build their own.
    """
    global _graph
    if _graph is None:
        _graph = build_graph()
    return _graph
