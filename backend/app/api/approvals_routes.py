"""The approval queue, over HTTP.

There is no endpoint that approves something on a schedule, in bulk, or by
default. Every decision names the person who made it, and both outcomes --
approve and send back -- take the same single call, so neither is the easy
path (rule 3).
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, visible_projects
from app.approvals import ApprovalError, decide, get_approval, list_approvals
from app.permissions import approvers_for, require

router = APIRouter(prefix="/approvals", tags=["approvals"])


class ApprovalOut(BaseModel):
    id: str
    item_type: str
    project_id: str | None = None
    title: str
    detail: str
    status: str
    created_at: str | None = None
    decided_by: str | None = None
    comment: str | None = None


class DecisionIn(BaseModel):
    approved: bool
    # A rejection without a reason sends the agent back around with nothing to
    # work from, so the note matters more than the verdict.
    comment: str | None = Field(default=None, max_length=2000)


def _out(a) -> ApprovalOut:
    return ApprovalOut(
        id=str(a.id),
        item_type=a.item_type,
        project_id=str(a.project_id) if a.project_id else None,
        title=a.title,
        detail=a.detail,
        status=a.status,
        created_at=a.created_at.isoformat() if a.created_at else None,
        decided_by=str(a.decided_by) if a.decided_by else None,
        comment=a.comment,
    )


@router.get("", response_model=list[ApprovalOut])
def list_queue(
    user: CurrentUser,
    status_filter: str = "pending",
    project_id: UUID | None = None,
) -> list[ApprovalOut]:
    """What is waiting on this company, oldest first."""
    if status_filter not in {"pending", "approved", "rejected"}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="status_filter must be pending, approved or rejected.",
        )
    visible = {p["id"] for p in visible_projects(user)}
    return [
        _out(a)
        for a in list_approvals(user.company_id, status=status_filter, project_id=project_id)
        if a.project_id in visible
    ]


@router.get("/{approval_id}", response_model=ApprovalOut)
def read_one(approval_id: UUID, user: CurrentUser) -> ApprovalOut:
    approval = get_approval(user.company_id, approval_id)
    visible = {p["id"] for p in visible_projects(user)}
    if approval is None or approval.project_id not in visible:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Approval not found.")
    return _out(approval)


@router.post("/{approval_id}/decide", response_model=ApprovalOut)
def decide_route(approval_id: UUID, body: DecisionIn, user: CurrentUser) -> ApprovalOut:
    """Approve or send back. The workflow continues only from here.

    Only someone allowed to sign this kind of item off on its project may
    decide it: a site engineer approves their daily report, a project manager
    anything else (blueprint, "Who approves what").
    """
    approval = get_approval(user.company_id, approval_id)
    if approval is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Approval not found.")
    require(
        user.company_id,
        user.user_id,
        approval.project_id,
        approvers_for(approval.item_type),
        f"decide a {approval.item_type.replace('_', ' ')}",
    )
    try:
        decided = decide(
            user.company_id,
            approval_id,
            decided_by=user.user_id,
            approved=body.approved,
            comment=body.comment,
        )
    except ApprovalError as exc:
        message = str(exc)
        # "Not found" covers another company's approval too, so the response
        # does not confirm that the id exists somewhere else.
        code = (
            status.HTTP_404_NOT_FOUND
            if "not found" in message.lower()
            else status.HTTP_409_CONFLICT
        )
        raise HTTPException(status_code=code, detail=message) from exc
    return _out(decided)
