"""The approval queue: agents draft, people send (CLAUDE.md rule 3).

A workflow that is about to do something irreversible -- send a report, change
a budget, raise an order -- pauses on a LangGraph `interrupt`. The pause is
recorded here as a row a person can find, and the workflow only continues when
someone decides.

Two things this module is careful about.

**It never auto-approves.** There is no timeout path, no default, no "approved
because nobody objected". A request that nobody answers stays pending for ever,
which is the correct behaviour: silence is not consent, and a report sent
because an engineer was on site all day is exactly the failure rule 3 exists
to prevent.

**A thread can only be resumed through a row that passes row-level security.**
LangGraph's checkpoint tables carry no company_id, so a caller who guessed a
thread id could otherwise resume someone else's workflow. Resuming is only
ever reached by first loading an `approvals` row, which is tenant-scoped, so a
thread id from the request is never used directly.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from app.db.session import tenant

log = logging.getLogger(__name__)


class ApprovalError(Exception):
    """The approval cannot be acted on."""


@dataclass(frozen=True)
class Approval:
    id: UUID
    item_type: str
    item_id: UUID | None
    project_id: UUID | None
    title: str
    detail: str
    status: str
    thread_id: str
    created_at: Any
    decided_by: UUID | None = None
    comment: str | None = None


def _row_to_approval(row: dict) -> Approval:
    return Approval(
        id=row["id"],
        item_type=row["item_type"],
        item_id=row.get("item_id"),
        project_id=row.get("project_id"),
        title=row.get("title") or row["item_type"],
        detail=row.get("detail") or "",
        status=row["status"],
        thread_id=row["thread_id"],
        created_at=row.get("created_at"),
        decided_by=row.get("decided_by"),
        comment=row.get("comment"),
    )


def record_pending(
    company_id: UUID,
    *,
    thread_id: str,
    item_type: str,
    title: str,
    detail: str = "",
    project_id: UUID | None = None,
    item_id: UUID | None = None,
    requested_from: UUID | None = None,
) -> UUID:
    """Record that a workflow is waiting for a decision.

    Idempotent per thread, and deliberately regardless of status. A resumed
    workflow re-runs its approval node from the top, by which time the row is
    no longer pending; matching only pending rows would raise a fresh request
    immediately after every decision, so each approval would reappear in the
    queue the moment it was answered.

    This assumes one approval per thread, which is what the current graph
    does. A workflow needing two would need a step key here as well.
    """
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM approvals WHERE thread_id = %s", (thread_id,))
        existing = cur.fetchone()
        if existing:
            return existing["id"]

        cur.execute(
            "INSERT INTO approvals"
            " (company_id, project_id, item_type, item_id, thread_id, title, detail,"
            "  requested_from, status)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'pending') RETURNING id",
            (
                company_id,
                project_id,
                item_type,
                item_id,
                thread_id,
                title,
                detail,
                requested_from,
            ),
        )
        return cur.fetchone()["id"]


def list_approvals(
    company_id: UUID, *, status: str = "pending", project_id: UUID | None = None
) -> list[Approval]:
    """What is waiting, oldest first -- the order an approver should work in."""
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT * FROM approvals"
            " WHERE status = %s AND (%s::uuid IS NULL OR project_id = %s)"
            " ORDER BY created_at",
            (status, project_id, project_id),
        )
        return [_row_to_approval(r) for r in cur.fetchall()]


def get_approval(company_id: UUID, approval_id: UUID) -> Approval | None:
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM approvals WHERE id = %s", (approval_id,))
        row = cur.fetchone()
    return _row_to_approval(row) if row else None


def _audit(company_id: UUID, actor: str, action: str, approval: Approval, detail: dict) -> None:
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO audit_log (company_id, actor, action, item_type, item_id, detail)"
            " VALUES (%s, %s, %s, %s, %s, %s)",
            (company_id, actor, action, "approval", approval.id, _json(detail)),
        )


def _json(value: dict) -> str:
    import json

    return json.dumps(value)


def _graph_for(thread_id: str):
    """The graph that paused on this thread.

    A thread id says which workflow is waiting. Sending every resume to the
    chat graph meant a submitted report was recorded as approved and then
    never resumed, because that graph had no such thread -- and the resume
    failure is swallowed on purpose, so nothing said so.
    """
    from app.agents.report_approval import THREAD_PREFIX, submit_graph

    if thread_id.startswith(THREAD_PREFIX):
        return submit_graph()

    from app.agents.graph import get_shared_graph

    return get_shared_graph()


def decide(
    company_id: UUID,
    approval_id: UUID,
    *,
    decided_by: UUID,
    approved: bool,
    comment: str | None = None,
    graph=None,
) -> Approval:
    """Record a person's decision and let the paused workflow continue.

    The decision is written before the workflow resumes. If resuming fails --
    a restart, a bug, a model outage -- the record of who decided what, and
    when, still exists. Losing the audit trail would be worse than losing the
    run, which can be retried.
    """
    approval = get_approval(company_id, approval_id)
    if approval is None:
        # Another company's approval looks exactly like one that never existed.
        raise ApprovalError("Approval not found.")
    if approval.status != "pending":
        raise ApprovalError(f"This was already {approval.status}.")

    status = "approved" if approved else "rejected"
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE approvals SET status = %s, decided_by = %s, decided_at = now(),"
            " comment = %s WHERE id = %s AND status = 'pending'",
            (status, decided_by, comment, approval_id),
        )
        if cur.rowcount != 1:
            # Someone else decided it between the read and the write.
            raise ApprovalError("This was already decided.")

    _audit(
        company_id,
        actor=f"user:{decided_by}",
        action=f"approval.{status}",
        approval=approval,
        detail={"comment": comment, "thread_id": approval.thread_id},
    )

    # Resume by the thread id stored on the row, never one supplied by the
    # caller: the row has already been checked against this company.
    try:
        from langgraph.types import Command

        (graph or _graph_for(approval.thread_id)).invoke(
            Command(resume={"approved": approved, "comment": comment}),
            config={"configurable": {"thread_id": approval.thread_id}},
        )
    except Exception:
        log.exception(
            "approval %s was recorded as %s but the workflow did not resume",
            approval_id,
            status,
        )

    decided = get_approval(company_id, approval_id)
    assert decided is not None
    return decided
