"""Delivering what a person approved. Never called before an approval.

The daily report is the first thing Infrava sends out of the company. It is
sent here, from the step that runs *after* a person approved it, to the
project's `report_recipients`. Each attempt is written to `outbound_messages`.

Statuses stay honest:

* no recipients, or email not configured -> the report stays "approved", and
  the reason is logged as a failed outbound row. It is not marked sent.
* every recipient accepted by the mail server -> "sent".
* the server refused -> "approved", with the error recorded, so it can be
  resent once fixed.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from app.db.session import tenant
from app.integrations.email import EmailError, send_email

log = logging.getLogger(__name__)


def _record(
    company_id: UUID | str,
    project_id: UUID | str,
    *,
    recipient: str,
    subject: str,
    body: str,
    item_id: UUID | None,
    status: str,
    error: str | None = None,
) -> None:
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO outbound_messages"
            " (company_id, project_id, channel, recipient, subject, body, item_type, item_id,"
            "  status, error)"
            " VALUES (%s, %s, 'email', %s, %s, %s, 'daily_report', %s, %s, %s)",
            (company_id, project_id, recipient, subject, body, item_id, status, error),
        )


@dataclass(frozen=True)
class ApprovedText:
    """What a person approved, word for word, and who and when."""

    text: str
    note: str


def approved_text(
    company_id: UUID | str, project_id: UUID | str, on_date: date
) -> ApprovedText | None:
    """The text the approver read, not a fresh rebuild: an update that arrived
    after the report was submitted has been approved by nobody."""
    from app.agents.report_approval import thread_for
    from app.agents.site_report import SITE_TZ

    base = thread_for(project_id, on_date)
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT a.detail, a.decided_at, u.name FROM approvals a"
            " LEFT JOIN users u ON u.id = a.decided_by"
            " WHERE (a.thread_id = %s OR starts_with(a.thread_id, %s)) AND a.status = 'approved'"
            " ORDER BY a.decided_at DESC LIMIT 1",
            (base, base + ":"),
        )
        row = cur.fetchone()
    if row is None or not row["detail"]:
        return None
    when = row["decided_at"].astimezone(SITE_TZ).strftime("%d %b %Y, %I:%M %p")
    by = f" by {row['name']}" if row["name"] else ""
    return ApprovedText(row["detail"], f"Approved{by} on {when}")


def report_pdf(company_id: UUID | str, project_id: UUID | str, on_date: date) -> tuple[str, bytes]:
    """(file name, PDF) for a day: the approved text, or the current draft marked DRAFT.

    Raises LookupError if there is no report for that day.
    """
    from app.agents.site_report import build_report, render_report
    from app.tools.report_pdf import render_pdf

    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT r.status, p.name AS project, c.name AS company FROM daily_reports r"
            " JOIN projects p ON p.id = r.project_id JOIN companies c ON c.id = r.company_id"
            " WHERE r.project_id = %s AND r.report_date = %s",
            (project_id, on_date),
        )
        row = cur.fetchone()
    if row is None:
        raise LookupError("There is no report for that date.")

    approved = (
        approved_text(company_id, project_id, on_date)
        if row["status"] in ("approved", "sent")
        else None
    )
    if approved:
        text, note = approved.text, approved.note
    else:
        report = build_report(company_id, project_id, on_date)
        text, note = render_report(report, project_name=row["project"], on_date=on_date), None
    # Plain ASCII: this goes into email and HTTP headers.
    slug = re.sub(r"[^A-Za-z0-9]+", "-", row["project"]).strip("-") or "project"
    name = f"DPR-{slug}-{on_date.isoformat()}{'' if approved else '-DRAFT'}.pdf"
    return name, render_pdf(text, company=row["company"], approved_note=note)


def _attachment(company_id, project_id, on_date: date) -> tuple[str, bytes] | None:
    """The PDF to attach. The email goes without it rather than not at all."""
    try:
        return report_pdf(company_id, project_id, on_date)
    except Exception:
        log.exception("PDF could not be made; emailing the report as text only")
        return None


def deliver_daily_report(
    company_id: UUID | str, project_id: UUID | str, on_date: date
) -> tuple[str, str]:
    """Email an *approved* report. Returns (new status, message for the approver)."""
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT r.id, r.status, p.name, p.report_recipients"
            " FROM daily_reports r JOIN projects p ON p.id = r.project_id"
            " WHERE r.project_id = %s AND r.report_date = %s",
            (project_id, on_date),
        )
        row = cur.fetchone()
    if row is None:
        return "none", "No report for that day."
    if row["status"] not in ("approved", "sent"):
        # The guard rule 3 rests on: whatever calls this, nothing that has
        # not been approved leaves the company.
        raise PermissionError(f"report is {row['status']}, not approved")

    approved = approved_text(company_id, project_id, on_date)
    if approved is None:
        raise PermissionError("no approved text on record for this report")
    text = approved.text
    subject = f"Daily progress report - {row['name']} - {on_date.strftime('%d %b %Y')}"
    recipients = list(row["report_recipients"] or [])

    from app.demo import is_demo

    if is_demo(company_id):
        return "approved", "Approved. Demo companies don't send email; in a pilot it goes out now."
    if not recipients:
        return "approved", "Approved. Not sent: this project has no report recipients set."

    try:
        send_email(recipients, subject, text, _attachment(company_id, project_id, on_date))
    except EmailError as exc:
        for r in recipients:
            _record(
                company_id,
                project_id,
                recipient=r,
                subject=subject,
                body=text,
                item_id=row["id"],
                status="failed",
                error=str(exc),
            )
        log.warning("approved report for %s %s not sent: %s", project_id, on_date, exc)
        return "approved", f"Approved. Not sent: {exc}"

    for r in recipients:
        _record(
            company_id,
            project_id,
            recipient=r,
            subject=subject,
            body=text,
            item_id=row["id"],
            status="sent",
        )
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE daily_reports SET status = 'sent', updated_at = now() WHERE id = %s",
            (row["id"],),
        )
    return "sent", f"Approved and emailed to {', '.join(recipients)}."
