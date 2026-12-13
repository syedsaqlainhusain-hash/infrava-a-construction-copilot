"""Submitting a day's report for approval.

Recording a site update and asking a person to sign off the day are two
different acts, and they used to be one. Every message from site paused its
own workflow for approval, so four messages left four identical rows in the
queue for the same report -- and a busy day would have left twenty.

The blueprint puts approval at the end: the report is written, *then* someone
approves it. So an update now only records and redrafts, and this is the one
place a report is submitted. The thread id is derived from the project and
the date rather than generated, which makes submitting twice land on the same
pause instead of a second one.

Rule 3 is unchanged by the move. Nothing here sends a report; approving marks
it approved, and sending it on is still a step nobody has built.
"""

from __future__ import annotations

import logging
from datetime import date
from typing import TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from app.approvals import record_pending
from app.db.session import tenant

log = logging.getLogger(__name__)


class SubmitState(TypedDict, total=False):
    company_id: str
    project_id: str
    report_date: str
    project_name: str
    draft: str
    approved: bool
    comment: str | None


# Threads are namespaced so a decision can be resumed on the graph that
# actually paused. Without this, approvals.decide() sent every resume to the
# chat graph, which had never heard of the thread -- and because that failure
# is deliberately swallowed to protect the audit trail, the report quietly
# stayed unapproved.
THREAD_PREFIX = "report:"


def thread_for(project_id: UUID | str, on_date: date) -> str:
    """One pause per project per day, by construction."""
    return f"{THREAD_PREFIX}{project_id}:{on_date.isoformat()}"


def _gate(state: SubmitState, config) -> SubmitState:
    """Queue the report, then wait. No timeout, no default (rule 3)."""
    thread_id = (config.get("configurable") or {}).get("thread_id")
    record_pending(
        UUID(state["company_id"]),
        thread_id=str(thread_id),
        item_type="daily_report",
        title=f"Daily progress report - {state['report_date']}",
        detail=state.get("draft") or "",
        project_id=UUID(state["project_id"]),
    )
    decision = interrupt({"type": "approval", "draft": state.get("draft")})
    return {
        "approved": bool(decision.get("approved")),
        "comment": decision.get("comment"),
    }


def _finish(state: SubmitState) -> SubmitState:
    """Record the outcome on the report itself.

    An approved report becomes 'approved', not 'sent': nothing has sent it.
    A report sent back returns to 'draft', so the day can be corrected and
    submitted again.
    """
    status = "approved" if state.get("approved") else "draft"
    with tenant(UUID(state["company_id"])) as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE daily_reports SET status = %s, updated_at = now()"
            " WHERE project_id = %s AND report_date = %s",
            (status, UUID(state["project_id"]), state["report_date"]),
        )
    return {}


_graph = None


def submit_graph():
    global _graph
    if _graph is None:
        from app.agents.graph import default_checkpointer

        g = StateGraph(SubmitState)
        g.add_node("gate", _gate)
        g.add_node("finish", _finish)
        g.add_edge(START, "gate")
        g.add_edge("gate", "finish")
        g.add_edge("finish", END)
        _graph = g.compile(checkpointer=default_checkpointer())
    return _graph


def submit_for_approval(
    company_id: UUID,
    project_id: UUID,
    on_date: date,
    *,
    draft: str,
    project_name: str = "",
) -> str:
    """Put the day's report in the queue. Returns the thread it waits on."""
    thread_id = thread_for(project_id, on_date)
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE daily_reports SET status = 'awaiting_approval', updated_at = now()"
            " WHERE project_id = %s AND report_date = %s AND status = 'draft'",
            (project_id, on_date),
        )
    submit_graph().invoke(
        {
            "company_id": str(company_id),
            "project_id": str(project_id),
            "report_date": on_date.isoformat(),
            "project_name": project_name,
            "draft": draft,
        },
        config={"configurable": {"thread_id": thread_id}},
    )
    return thread_id
