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

    # Exactly the text the approver read, not a fresh rebuild: an update that
    # arrived after the report was submitted has been approved by nobody.
    from app.agents.report_approval import thread_for

    base = thread_for(project_id, on_date)
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT detail FROM approvals"
            " WHERE (thread_id = %s OR starts_with(thread_id, %s)) AND status = 'approved'"
            " ORDER BY decided_at DESC LIMIT 1",
            (base, base + ":"),
        )
        approval = cur.fetchone()
    if approval is None or not approval["detail"]:
        raise PermissionError("no approved text on record for this report")
    text = approval["detail"]
    subject = f"Daily progress report - {row['name']} - {on_date.strftime('%d %b %Y')}"
    recipients = list(row["report_recipients"] or [])

    from app.demo import is_demo

    if is_demo(company_id):
        return "approved", "Approved. Demo companies don't send email; in a pilot it goes out now."
    if not recipients:
        return "approved", "Approved. Not sent: this project has no report recipients set."

    try:
        send_email(recipients, subject, text)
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
