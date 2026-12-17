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

Rule 3 is unchanged by the move. A report is emailed only from `_finish`,
which runs after a person approved it, and only to the project's recipients.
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
    """One pause per project per day. After a rejection, see _open_thread."""
    return f"{THREAD_PREFIX}{project_id}:{on_date.isoformat()}"


def _open_thread(company_id: UUID, project_id: UUID, on_date: date) -> str:
    """The thread this submission waits on.

    A report sent back and corrected is a new request. Reusing its thread
    would find the old, already rejected row and queue nothing, so each
    rejection moves the next submission to a thread of its own.
    """
    base = thread_for(project_id, on_date)
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) AS n FROM approvals"
            " WHERE (thread_id = %s OR starts_with(thread_id, %s)) AND status = 'rejected'",
            (base, base + ":"),
        )
        rejected = cur.fetchone()["n"]
    return f"{base}:{rejected + 1}" if rejected else base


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
    """Record the outcome on the report, and deliver it if approved.

    Approved -> 'approved', then emailed to the project's report recipients
    (app/delivery.py), which marks it 'sent' only if the mail server took it.
    Sent back -> 'draft', so the day can be corrected and submitted again.

    Delivery happens here, after the interrupt, and nowhere else: the only
    path to an outgoing report runs through a person's decision (rule 3).
    """
    approved = bool(state.get("approved"))
    status = "approved" if approved else "draft"
    company_id = UUID(state["company_id"])
    project_id = UUID(state["project_id"])
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE daily_reports SET status = %s, updated_at = now()"
            " WHERE project_id = %s AND report_date = %s",
            (status, project_id, state["report_date"]),
        )
    if approved:
        from app.delivery import deliver_daily_report

        try:
            deliver_daily_report(company_id, project_id, date.fromisoformat(state["report_date"]))
        except Exception:
            # The approval stands; delivery can be retried from the API.
            log.exception("approved report could not be delivered")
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
    thread_id = _open_thread(company_id, project_id, on_date)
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
