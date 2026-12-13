"""Daily progress reports: read one, and submit one for approval.

Submitting is a separate call from recording an update, and deliberately so:
the day's report is signed off once, by a person who has read it, not once per
message from site.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from app.agents.report_approval import submit_for_approval, thread_for
from app.agents.site_report import build_report, render_report, site_date
from app.api.deps import CurrentUser, project_or_404
from app.db.session import tenant
from app.tools.reports import MergedReport

router = APIRouter(tags=["reports"])


class ReportOut(BaseModel):
    project_id: str
    report_date: date
    status: str
    data: MergedReport
    text: str


class SubmitOut(BaseModel):
    report_date: date
    status: str
    approval_thread: str
    message: str


def _status(company_id: UUID, project_id: UUID, on_date: date) -> str:
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT status FROM daily_reports WHERE project_id = %s AND report_date = %s",
            (project_id, on_date),
        )
        row = cur.fetchone()
    return row["status"] if row else "none"


@router.get("/projects/{project_id}/reports/{on_date}", response_model=ReportOut)
def read_report(project_id: UUID, on_date: date, user: CurrentUser) -> ReportOut:
    """The day's report, rebuilt from the updates behind it."""
    project = project_or_404(user.company_id, project_id)
    report = build_report(user.company_id, project_id, on_date)
    return ReportOut(
        project_id=str(project_id),
        report_date=on_date,
        status=_status(user.company_id, project_id, on_date),
        data=report,
        text=render_report(report, project_name=project["name"], on_date=on_date),
    )


@router.get("/projects/{project_id}/reports", response_model=ReportOut)
def read_todays_report(project_id: UUID, user: CurrentUser) -> ReportOut:
    """Today's report, in site-local time."""
    return read_report(project_id, site_date(), user)


@router.post(
    "/projects/{project_id}/reports/{on_date}/submit",
    response_model=SubmitOut,
    status_code=status.HTTP_202_ACCEPTED,
)
def submit_report(project_id: UUID, on_date: date, user: CurrentUser) -> SubmitOut:
    """Put the day's report in the approval queue. Submitting twice is harmless."""
    project = project_or_404(user.company_id, project_id)
    current = _status(user.company_id, project_id, on_date)
    if current == "none":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="There is no report for that date yet. Send a site update first.",
        )
    if current in {"approved", "sent"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"This report was already {current}.",
        )

    report = build_report(user.company_id, project_id, on_date)
    submit_for_approval(
        user.company_id,
        project_id,
        on_date,
        draft=render_report(report, project_name=project["name"], on_date=on_date),
        project_name=project["name"],
    )
    return SubmitOut(
        report_date=on_date,
        status=_status(user.company_id, project_id, on_date),
        approval_thread=thread_for(project_id, on_date),
        message="In the approval queue. It is not sent to anyone until a person approves it.",
    )
