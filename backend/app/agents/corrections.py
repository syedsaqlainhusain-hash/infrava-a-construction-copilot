"""Correcting a site update that was read wrongly or reported wrongly.

"280 bags" typed for 28, a voice note misheard, a pour reported twice: the
report, the stock and the wastage figures all inherit the mistake, so a
person must be able to fix it at the source. A correction:

* replaces the update's extracted items with what the person enters (rule 1
  holds: the numbers come from a person, not the model), or excludes the
  update from the report altogether;
* keeps the original message and the before/after, with the reason and who
  made it, in `site_update_corrections` -- nothing is deleted;
* rewrites the update's material movements, so stock and reconciliation see
  the corrected figures;
* rebuilds that day's report.

A day whose report is already approved is not changed underneath its
approval: what was approved, and perhaps sent, stays what was approved.
"""

from __future__ import annotations

import json
from datetime import date
from uuid import UUID

from app.agents.site_report import SITE_TZ, build_report, save_report
from app.db.session import tenant
from app.tools.reports import Extraction


class CorrectionError(ValueError):
    """The correction cannot be made. `conflict` means the day is locked."""

    def __init__(self, message: str, conflict: bool = False):
        super().__init__(message)
        self.conflict = conflict


def list_updates(company_id: UUID, project_id: UUID, on_date: date) -> list[dict]:
    """A day's updates, oldest first, with what was read from each."""
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT s.id, s.received_at, s.channel, s.kind, s.transcript, s.extracted,"
            "       s.excluded_at, s.file_url, u.name AS sender,"
            "       (SELECT count(*) FROM site_update_corrections c"
            "         WHERE c.update_id = s.id) AS corrections"
            " FROM site_updates s LEFT JOIN users u ON u.id = s.sender_id"
            " WHERE s.project_id = %s"
            "   AND (s.received_at AT TIME ZONE 'Asia/Kolkata')::date = %s"
            " ORDER BY s.received_at",
            (project_id, on_date),
        )
        return cur.fetchall()


def correct_update(
    company_id: UUID,
    project_id: UUID,
    update_id: UUID,
    *,
    reason: str,
    corrected_by: UUID,
    extraction: Extraction | None = None,
    exclude: bool = False,
) -> tuple[date, str]:
    """Apply a correction. Returns (the day it belongs to, that day's report status)."""
    if not exclude and extraction is None:
        raise CorrectionError("Send the corrected items, or exclude the update.")
    if not reason.strip():
        raise CorrectionError("Say why it is being corrected.")

    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, extracted, excluded_at, received_at FROM site_updates"
            " WHERE id = %s AND project_id = %s FOR UPDATE",
            (update_id, project_id),
        )
        row = cur.fetchone()
        if row is None:
            raise CorrectionError("Update not found.")
        on_date = row["received_at"].astimezone(SITE_TZ).date()

        # Lock the day's report row too, so an approval cannot slip in
        # between this check and the rebuild.
        cur.execute(
            "SELECT status FROM daily_reports WHERE project_id = %s AND report_date = %s"
            " FOR UPDATE",
            (project_id, on_date),
        )
        report = cur.fetchone()
        if report and report["status"] in ("approved", "sent"):
            raise CorrectionError(
                f"The report for {on_date.isoformat()} is already {report['status']}, "
                "so its figures cannot change. Record the correction in a new update.",
                conflict=True,
            )

        after = None if exclude else extraction.model_dump()
        cur.execute(
            "INSERT INTO site_update_corrections"
            " (company_id, project_id, update_id, before, after, excluded, reason, corrected_by)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (
                company_id,
                project_id,
                update_id,
                json.dumps(row["extracted"]) if row["extracted"] is not None else None,
                json.dumps(after) if after is not None else None,
                exclude,
                reason.strip(),
                corrected_by,
            ),
        )
        if exclude:
            cur.execute("UPDATE site_updates SET excluded_at = now() WHERE id = %s", (update_id,))
        else:
            cur.execute(
                "UPDATE site_updates SET extracted = %s, excluded_at = NULL WHERE id = %s",
                (json.dumps(after), update_id),
            )

        # Movements follow the update: removed with it, or rewritten.
        cur.execute("DELETE FROM material_movements WHERE source_update_id = %s", (update_id,))
        if not exclude:
            cur.executemany(
                "INSERT INTO material_movements"
                " (company_id, project_id, movement, material, quantity, unit, challan_no,"
                "  on_date, source_update_id)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                [
                    (
                        company_id,
                        project_id,
                        m.movement,
                        m.material,
                        m.quantity,
                        m.unit or "",
                        m.challan_no or None,
                        on_date,
                        update_id,
                    )
                    for m in extraction.materials
                ],
            )
        cur.execute(
            "INSERT INTO audit_log (company_id, actor, action, item_type, item_id, detail)"
            " VALUES (%s, %s, %s, 'site_update', %s, %s)",
            (
                company_id,
                f"user:{corrected_by}",
                "site_update.excluded" if exclude else "site_update.corrected",
                update_id,
                json.dumps({"reason": reason.strip(), "date": on_date.isoformat()}),
            ),
        )

    save_report(company_id, project_id, on_date, build_report(company_id, project_id, on_date))
    return on_date, (report["status"] if report else "draft")
