"""The project overview: what a project manager looks at first.

Every figure is counted or summed here, from stored rows (rule 1). Nothing is
estimated: a day without a report shows "none", not zero labour.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from app.agents.site_report import build_report, site_date
from app.api.deps import CurrentUser, project_or_404
from app.db.session import tenant
from app.tools.reports import PlanRow

router = APIRouter(tags=["overview"])


class TodayOut(BaseModel):
    report_date: date
    report_status: str
    updates: int
    labour_total: int
    work_items: int
    behind_plan: list[str]
    against_plan: list[PlanRow]
    weather: str
    issues: int


class RecentUpdate(BaseModel):
    id: str
    channel: str
    kind: str
    text: str
    received_at: str
    sender: str | None


class MaterialFlag(BaseModel):
    material: str
    status: str
    variance_pct: float | None
    unit: str


class OverviewOut(BaseModel):
    project_id: str
    project_name: str
    today: TodayOut
    pending_approvals: int
    documents: int
    current_drawings: int
    boq_items: int
    reports_last_7_days: dict[str, str]
    last_reconciliation: dict | None
    material_flags: list[MaterialFlag]
    recent_updates: list[RecentUpdate]


@router.get("/projects/{project_id}/overview", response_model=OverviewOut)
def overview(project_id: UUID, user: CurrentUser) -> OverviewOut:
    project = project_or_404(user, project_id)
    today = site_date()
    report = build_report(user.company_id, project_id, today)

    with tenant(user.company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT status FROM daily_reports WHERE project_id = %s AND report_date = %s",
            (project_id, today),
        )
        row = cur.fetchone()
        report_status = row["status"] if row else "none"

        cur.execute(
            "SELECT"
            " (SELECT count(*) FROM approvals WHERE project_id = %(p)s AND status = 'pending') AS a,"
            " (SELECT count(*) FROM documents WHERE project_id = %(p)s) AS d,"
            " (SELECT count(*) FROM drawing_register WHERE project_id = %(p)s"
            "    AND status = 'current') AS g,"
            " (SELECT count(*) FROM boq_items WHERE project_id = %(p)s) AS b",
            {"p": project_id},
        )
        counts = cur.fetchone()

        cur.execute(
            "SELECT report_date, status FROM daily_reports WHERE project_id = %s"
            " AND report_date > %s - 7 AND report_date <= %s ORDER BY report_date",
            (project_id, today, today),
        )
        week = {r["report_date"].isoformat(): r["status"] for r in cur.fetchall()}

        cur.execute(
            "SELECT id, period_from, period_to, flagged, created_at, result"
            " FROM reconciliation_runs WHERE project_id = %s ORDER BY created_at DESC LIMIT 1",
            (project_id,),
        )
        run = cur.fetchone()

        cur.execute(
            "SELECT s.id, s.channel, s.kind, coalesce(s.transcript, '') AS text, s.received_at,"
            " u.name AS sender FROM site_updates s LEFT JOIN users u ON u.id = s.sender_id"
            " WHERE s.project_id = %s ORDER BY s.received_at DESC LIMIT 10",
            (project_id,),
        )
        recent = cur.fetchall()

    flags: list[MaterialFlag] = []
    last = None
    if run:
        last = {
            "id": str(run["id"]),
            "period_from": run["period_from"].isoformat(),
            "period_to": run["period_to"].isoformat(),
            "flagged": run["flagged"],
            "created_at": run["created_at"].isoformat(),
        }
        flags = [
            MaterialFlag(
                material=x["material"],
                status=x["status"],
                variance_pct=x.get("variance_pct"),
                unit=x.get("unit", ""),
            )
            for x in (run["result"] or {}).get("lines", [])
            if x.get("status") in ("excess", "shortfall")
        ]

    return OverviewOut(
        project_id=str(project_id),
        project_name=project["name"],
        today=TodayOut(
            report_date=today,
            report_status=report_status,
            updates=report.update_count,
            labour_total=report.labour_total,
            work_items=len(report.work_done),
            behind_plan=[p.activity for p in report.against_plan if p.behind],
            against_plan=report.against_plan,
            weather=report.weather,
            issues=len(report.issues),
        ),
        pending_approvals=counts["a"],
        documents=counts["d"],
        current_drawings=counts["g"],
        boq_items=counts["b"],
        reports_last_7_days=week,
        last_reconciliation=last,
        material_flags=flags,
        recent_updates=[
            RecentUpdate(
                id=str(r["id"]),
                channel=r["channel"],
                kind=r["kind"],
                text=r["text"][:500],
                received_at=r["received_at"].isoformat(),
                sender=r["sender"],
            )
            for r in recent
        ],
    )
