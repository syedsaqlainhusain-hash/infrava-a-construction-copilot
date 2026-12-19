"""Daily progress reports: read one, and submit one for approval.

Submitting is a separate call from recording an update, and deliberately so:
the day's report is signed off once, by a person who has read it, not once per
message from site.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.agents.corrections import CorrectionError, correct_update, list_updates
from app.agents.report_approval import submit_for_approval
from app.agents.site_report import build_report, render_report, site_date
from app.api.deps import CurrentUser, project_or_404
from app.config import get_settings
from app.db.session import tenant
from app.permissions import MANAGERS, REPORTERS, approvers_for, require
from app.tools.reports import Extraction, MergedReport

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
    project = project_or_404(user, project_id)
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


@router.get(
    "/projects/{project_id}/reports/{on_date}/pdf",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}},
)
def read_report_pdf(project_id: UUID, on_date: date, user: CurrentUser) -> Response:
    """The day's report to print or forward: as approved, or marked DRAFT."""
    project_or_404(user, project_id)
    from app.delivery import report_pdf

    try:
        name, data = report_pdf(user.company_id, project_id, on_date)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return Response(
        data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.post(
    "/projects/{project_id}/reports/{on_date}/submit",
    response_model=SubmitOut,
    status_code=status.HTTP_202_ACCEPTED,
)
def submit_report(project_id: UUID, on_date: date, user: CurrentUser) -> SubmitOut:
    """Put the day's report in the approval queue. Submitting twice is harmless."""
    project = project_or_404(user, project_id)
    require(user.company_id, user.user_id, project_id, REPORTERS, "submit the daily report")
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
    thread_id = submit_for_approval(
        user.company_id,
        project_id,
        on_date,
        draft=render_report(report, project_name=project["name"], on_date=on_date),
        project_name=project["name"],
    )
    return SubmitOut(
        report_date=on_date,
        status=_status(user.company_id, project_id, on_date),
        approval_thread=thread_id,
        message="In the approval queue. It is not sent to anyone until a person approves it.",
    )


# ------------------------------------------------------------ corrections


class UpdateOut(BaseModel):
    id: str
    received_at: str
    channel: str
    kind: str
    sender: str | None
    text: str
    extracted: Extraction | None
    excluded: bool
    corrections: int
    file_url: str | None


class CorrectionIn(BaseModel):
    # The corrected items, entered by a person. Omit only when excluding.
    extracted: Extraction | None = None
    exclude: bool = False
    reason: str = Field(min_length=3, max_length=1000)


class CorrectionOut(BaseModel):
    report_date: date
    report_status: str
    message: str


@router.get("/projects/{project_id}/reports/{on_date}/updates", response_model=list[UpdateOut])
def day_updates(project_id: UUID, on_date: date, user: CurrentUser) -> list[UpdateOut]:
    """Every update behind a day's report, with what was read from it."""
    project_or_404(user, project_id)
    return [
        UpdateOut(
            id=str(r["id"]),
            received_at=r["received_at"].isoformat(),
            channel=r["channel"],
            kind=r["kind"],
            sender=r["sender"],
            text=r["transcript"] or "",
            extracted=Extraction.model_validate(r["extracted"]) if r["extracted"] else None,
            excluded=r["excluded_at"] is not None,
            corrections=r["corrections"],
            file_url=r["file_url"],
        )
        for r in list_updates(user.company_id, project_id, on_date)
    ]


# What a browser may show in the page. Anything else a person sent is a download.
SHOWN_INLINE = {
    ".jpg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".ogg": "audio/ogg",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
}


@router.get("/projects/{project_id}/updates/{update_id}/file", response_class=FileResponse)
def update_file(project_id: UUID, update_id: UUID, user: CurrentUser) -> FileResponse:
    """The photo, voice note or file sent with a site update."""
    project_or_404(user, project_id)
    with tenant(user.company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT file_url FROM site_updates WHERE id = %s AND project_id = %s",
            (update_id, project_id),
        )
        row = cur.fetchone()
    store = Path(get_settings().storage_dir).resolve()
    path = (store / row["file_url"]).resolve() if row and row["file_url"] else None
    if path is None or not path.is_relative_to(store) or not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That file is not available.")
    media_type = SHOWN_INLINE.get(path.suffix.lower())
    return FileResponse(
        path,
        media_type=media_type or "application/octet-stream",
        filename=path.name,
        content_disposition_type="inline" if media_type else "attachment",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=3600"},
    )


@router.patch("/projects/{project_id}/updates/{update_id}", response_model=CorrectionOut)
def correct(
    project_id: UUID, update_id: UUID, body: CorrectionIn, user: CurrentUser
) -> CorrectionOut:
    """Correct what an update said, or leave it out of the report. Nothing is deleted."""
    project_or_404(user, project_id)
    require(user.company_id, user.user_id, project_id, REPORTERS, "correct site updates")
    try:
        on_date, report_status = correct_update(
            user.company_id,
            project_id,
            update_id,
            reason=body.reason,
            corrected_by=user.user_id,
            extraction=body.extracted,
            exclude=body.exclude,
        )
    except CorrectionError as exc:
        code = (
            status.HTTP_409_CONFLICT
            if exc.conflict
            else status.HTTP_404_NOT_FOUND
            if "not found" in str(exc)
            else status.HTTP_422_UNPROCESSABLE_CONTENT
        )
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    message = "Corrected. The day's report has been rebuilt."
    if report_status == "awaiting_approval":
        message += (
            " It is waiting for approval with the old figures: send it back and submit "
            "it again so the approver sees this correction."
        )
    return CorrectionOut(report_date=on_date, report_status=report_status, message=message)


class SendOut(BaseModel):
    report_date: date
    status: str
    message: str


@router.post("/projects/{project_id}/reports/{on_date}/send", response_model=SendOut)
def send_again(project_id: UUID, on_date: date, user: CurrentUser) -> SendOut:
    """Email an approved report again: after a failed send, or to new recipients.

    Sends the text that was approved, never a rebuilt one.
    """
    project_or_404(user, project_id)
    require(
        user.company_id,
        user.user_id,
        project_id,
        approvers_for("daily_report") | MANAGERS,
        "send the daily report",
    )
    from app.delivery import deliver_daily_report

    try:
        new_status, message = deliver_daily_report(user.company_id, project_id, on_date)
    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only an approved report can be sent.",
        ) from exc
    if new_status == "none":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=message)
    return SendOut(report_date=on_date, status=new_status, message=message)
