"""Reminders on Telegram, so a day's report is complete and gets approved.

Two a day at most per project (docs/mvp-blueprint.md):

* **5:30 pm, to the site engineers:** nothing to report from yet today, or the report so far
  has no labour count or no weather. Only for a project in use (an update in
  the last week), and not on Sunday for having no update at all.
* **9 pm, to those who can act:** the report is waiting for approval (sent with
  its text and the approve buttons), or is still a draft nobody submitted.

A reminder only asks. Nothing is submitted, approved or sent because time
passed (rule 3). The wording is fixed, not written by a model.

They are sent by the Telegram bot process, which already has to be a single
copy. Each is claimed in `reminders_sent` before it goes out, so a restart
cannot repeat one.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Literal
from uuid import UUID

from app.agents.site_report import SITE_TZ, build_report
from app.config import get_settings
from app.db.session import connection, tenant
from app.integrations.telegram import TelegramError
from app.permissions import approvers_for
from app.tools.reports import MergedReport

log = logging.getLogger(__name__)

Kind = Literal["missing_info", "not_approved"]

# A bot started late must not send the afternoon's reminder at midnight.
LATEST = time(23, 0)
IN_USE_DAYS = 7
SUNDAY = 6


@dataclass(frozen=True)
class Reminder:
    text: str
    options: list | None = None


# ------------------------------------------------------------------- pure


def due_kind(now: datetime) -> Kind | None:
    """Which reminder belongs to this moment, in site time."""
    s = get_settings()
    clock = now.astimezone(SITE_TZ).time()
    if clock >= LATEST:
        return None
    if clock >= s.remind_approval_at:
        return "not_approved"
    if clock >= s.remind_missing_at:
        return "missing_info"
    return None


def missing_text(report: MergedReport, project_name: str, on_date: date) -> str | None:
    """What to ask the engineer for, or None if the essentials are there."""
    if report.update_count == 0:
        if on_date.weekday() == SUNDAY:
            return None
        return (
            f"{project_name}: no work, labour or material reported yet today. Send it "
            "as a message or a voice note, and I'll build the daily report."
        )
    missing = []
    if not report.manpower:
        missing.append("labour count")
    if not report.weather:
        missing.append("weather")
    if not missing:
        return None
    return (
        f"{project_name}: today's report has no {' and no '.join(missing)} yet. "
        "Send it here and I'll add it."
    )


# ---------------------------------------------------------------- who, what


def _linked_people() -> dict[UUID, dict[UUID, int]]:
    """{company: {user: telegram chat}} for everyone who can be reached.

    The same join as app.auth.lookup_telegram: changing or removing someone's
    number ends their reminders along with their access.
    """
    with connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT d.company_id, d.user_id, t.telegram_user_id FROM telegram_links t"
            " JOIN phone_directory d ON d.phone = t.phone AND d.user_id = t.user_id"
        )
        people: dict[UUID, dict[UUID, int]] = {}
        for r in cur.fetchall():
            people.setdefault(r["company_id"], {})[r["user_id"]] = r["telegram_user_id"]
    return people


def _recipients(
    company_id: UUID, project_id: UUID, roles: set[str], reachable: dict[UUID, int]
) -> list[tuple[UUID, int]]:
    """Project members with one of `roles`; if none can be reached, the admins."""
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT u.id FROM users u JOIN project_members m ON m.user_id = u.id"
            " WHERE m.project_id = %s AND m.role = ANY (%s) AND u.reminders AND u.id = ANY (%s)",
            (project_id, list(roles), list(reachable)),
        )
        rows = cur.fetchall()
        if not rows:
            cur.execute(
                "SELECT id FROM users WHERE is_admin AND reminders AND id = ANY (%s)",
                (list(reachable),),
            )
            rows = cur.fetchall()
    return [(r["id"], reachable[r["id"]]) for r in rows]


def _projects_in_use(company_id: UUID, on_date: date) -> list[dict]:
    since = datetime.combine(on_date - timedelta(days=IN_USE_DAYS), time(), tzinfo=SITE_TZ)
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT p.id, p.name, coalesce(r.status, 'none') AS status FROM projects p"
            " LEFT JOIN daily_reports r ON r.project_id = p.id AND r.report_date = %s"
            " WHERE coalesce((p.settings ->> 'reminders')::boolean, true)"
            " AND EXISTS (SELECT 1 FROM site_updates s"
            "             WHERE s.project_id = p.id AND s.received_at >= %s)",
            (on_date, since),
        )
        return cur.fetchall()


def _compose(
    company_id: UUID, project: dict, kind: Kind, on_date: date
) -> tuple[set[str], Reminder] | None:
    """Who should hear what about this project now, or None if all is well."""
    if kind == "missing_info":
        if project["status"] not in ("none", "draft"):
            return None  # submitted or decided: it is no longer the engineer's to fill
        text = missing_text(
            build_report(company_id, project["id"], on_date), project["name"], on_date
        )
        return ({"site_engineer"}, Reminder(text)) if text else None

    if project["status"] == "draft":
        return (
            {"site_engineer", "project_manager"},
            Reminder(
                f"{project['name']}: today's report is still a draft and has not been "
                "submitted. Submit it from Daily reports in the web app."
            ),
        )
    if project["status"] == "awaiting_approval":
        from app.agents.report_approval import thread_for
        from app.approvals import list_approvals
        from app.channels.conversation import approval_buttons

        base = thread_for(project["id"], on_date)
        for a in list_approvals(company_id, project_id=project["id"]):
            if a.thread_id == base or a.thread_id.startswith(base + ":"):
                # With its text: nobody should approve what they were not shown.
                return (
                    approvers_for(a.item_type),
                    Reminder(
                        f"Waiting for your approval. It has not been sent to anyone.\n\n{a.detail}",
                        approval_buttons(a),
                    ),
                )
    return None


# ------------------------------------------------------------------ sending


def _claim(company_id: UUID, project_id: UUID, user_id: UUID, kind: Kind, on_date: date) -> bool:
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO reminders_sent (company_id, project_id, user_id, kind, on_date)"
            " VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
            (company_id, project_id, user_id, kind, on_date),
        )
        return cur.rowcount == 1


def _not_sent(
    company_id: UUID, project_id: UUID, user_id: UUID, kind: Kind, on_date: date, exc: TelegramError
) -> None:
    """Keep the claim if Telegram refused (the bot was blocked); else free it to retry."""
    key = (project_id, user_id, kind, on_date)
    where = " WHERE project_id = %s AND user_id = %s AND kind = %s AND on_date = %s"
    with tenant(company_id) as conn, conn.cursor() as cur:
        if exc.code in (400, 403):
            cur.execute("UPDATE reminders_sent SET error = %s" + where, (str(exc), *key))
        else:
            cur.execute("DELETE FROM reminders_sent" + where, key)
    log.warning("reminder not sent: %s", exc)


def send_due(send: Callable[..., object], now: datetime | None = None) -> int:
    """Send whatever is due and not yet sent today. Returns how many went out."""
    moment = now or datetime.now(SITE_TZ)
    kind = due_kind(moment)
    if kind is None:
        return 0
    on_date = moment.astimezone(SITE_TZ).date()
    sent = 0
    for company_id, reachable in _linked_people().items():
        try:
            for project in _projects_in_use(company_id, on_date):
                found = _compose(company_id, project, kind, on_date)
                if found is None:
                    continue
                roles, reminder = found
                for user_id, chat in _recipients(company_id, project["id"], roles, reachable):
                    if not _claim(company_id, project["id"], user_id, kind, on_date):
                        continue
                    try:
                        send(str(chat), reminder.text, options=reminder.options)
                        sent += 1
                    except TelegramError as exc:
                        _not_sent(company_id, project["id"], user_id, kind, on_date, exc)
        except Exception:
            # One company's problem must not silence the others.
            log.exception("reminders failed for a company")
    return sent
