"""The Material Reconciliation agent.

It has no prompt. Every input is already structured: work done comes from the
daily reports (each one rebuilt from stored extractions), movements from
`material_movements`, norms from `consumption_norms`. The reconciliation is
`app/tools/reconciliation.py`, and the reply is rendered from its result by
code. There is nothing here for a model to do that it could do more reliably
than arithmetic, and rule 1 says it must not try.

What it does:

1. loads the period's work, movements (with earlier stock counts, for the
   opening balance) and norms;
2. reconciles in Python;
3. stores the run, so a figure quoted later can be traced to the run behind
   it, and writes an audit entry;
4. renders a short reply for chat or WhatsApp.

A flag is a question for the store keeper and the engineer, not an accusation:
the wording says "check", and the reply always states the basis (stock count
or issues) and what was left out.
"""

from __future__ import annotations

import json
import logging
from collections import Counter
from datetime import date, timedelta
from uuid import UUID

from app.agents.site_report import build_report, site_date
from app.db.session import tenant
from app.tools.reconciliation import (
    DEFAULT_TOLERANCE_PCT,
    MovementRecord,
    Norm,
    ReconciliationResult,
    WorkRecord,
    name_key,
    reconcile_period,
)

log = logging.getLogger(__name__)

# The longest period one run may cover. A year of daily reports is rebuilt
# report by report; anything longer is a reporting job, not a chat reply.
MAX_PERIOD_DAYS = 366


class ReconciliationError(ValueError):
    pass


# ----------------------------------------------------------------- loading


def load_norms(company_id: UUID | str, project_id: UUID | str) -> list[Norm]:
    """The project's own norms and the company's defaults."""
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, project_id, activity, aliases, material, qty_per_unit, unit,"
            "       work_unit, source"
            " FROM consumption_norms"
            " WHERE project_id = %s OR project_id IS NULL"
            " ORDER BY activity, material",
            (project_id,),
        )
        rows = cur.fetchall()
    return [
        Norm(
            id=str(r["id"]),
            activity=r["activity"],
            aliases=list(r["aliases"] or []),
            material=r["material"],
            qty_per_unit=float(r["qty_per_unit"]),
            unit=r["unit"] or "",
            work_unit=r["work_unit"] or "",
            source=r["source"] or "",
            project_specific=r["project_id"] is not None,
        )
        for r in rows
    ]


def load_movements(
    company_id: UUID | str, project_id: UUID | str, period_to: date
) -> list[MovementRecord]:
    """Every movement up to the end of the period.

    Earlier ones are needed for the opening stock count; reconcile_period
    itself only counts flows inside the period.
    """
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT movement, material, quantity, unit, on_date FROM material_movements"
            " WHERE project_id = %s AND on_date <= %s ORDER BY on_date, created_at",
            (project_id, period_to),
        )
        rows = cur.fetchall()
    return [
        MovementRecord(
            movement=r["movement"],
            material=r["material"],
            quantity=float(r["quantity"]),
            unit=r["unit"] or "",
            on_date=r["on_date"],
        )
        for r in rows
    ]


def report_days(
    company_id: UUID | str, project_id: UUID | str, period_from: date, period_to: date
) -> list[date]:
    """Site-local days in the period that have at least one extracted update."""
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT DISTINCT (received_at AT TIME ZONE 'Asia/Kolkata')::date AS day"
            " FROM site_updates"
            " WHERE project_id = %s AND extracted IS NOT NULL"
            "   AND (received_at AT TIME ZONE 'Asia/Kolkata')::date BETWEEN %s AND %s"
            " ORDER BY day",
            (project_id, period_from, period_to),
        )
        return [r["day"] for r in cur.fetchall()]


def load_work(
    company_id: UUID | str, project_id: UUID | str, period_from: date, period_to: date
) -> tuple[list[WorkRecord], list[str]]:
    """Quantified work from each day's report, and notes on what was doubtful.

    Read through build_report so that work reported twice on one day is
    counted once, exactly as the daily report counts it.
    """
    work: list[WorkRecord] = []
    notes: list[str] = []
    for day in report_days(company_id, project_id, period_from, period_to):
        report = build_report(company_id, project_id, day)
        keys = Counter(
            (name_key(w.activity), name_key(w.location), name_key(w.unit))
            for w in report.work_done
            if w.quantity is not None
        )
        doubtful = sorted({k[0] for k, n in keys.items() if n > 1})
        if doubtful:
            notes.append(
                f"{day.isoformat()}: {', '.join(doubtful)} reported more than once with "
                "different quantities; all were counted. Check that day's report."
            )
        unquantified = [w.activity for w in report.work_done if w.quantity is None]
        if unquantified:
            notes.append(
                f"{day.isoformat()}: no quantity for {', '.join(unquantified)}; not counted."
            )
        work += [
            WorkRecord(activity=w.activity, quantity=w.quantity, unit=w.unit, on_date=day)
            for w in report.work_done
            if w.quantity is not None
        ]
    return work, notes


# --------------------------------------------------------------------- run


def default_period(today: date | None = None) -> tuple[date, date]:
    """Month to date, in site time: the period a QS reconciles by default."""
    today = today or site_date()
    return today.replace(day=1), today


def run_reconciliation(
    company_id: UUID | str,
    project_id: UUID | str,
    *,
    period_from: date | None = None,
    period_to: date | None = None,
    tolerance_pct: float = DEFAULT_TOLERANCE_PCT,
    created_by: UUID | str | None = None,
    actor: str = "agent:material_reconciliation",
) -> tuple[UUID, ReconciliationResult]:
    """Reconcile a period, store the run, and return (run id, result)."""
    default_from, default_to = default_period()
    period_from = period_from or default_from
    period_to = period_to or default_to
    if period_to < period_from:
        raise ReconciliationError("The period ends before it starts.")
    if (period_to - period_from) > timedelta(days=MAX_PERIOD_DAYS):
        raise ReconciliationError(f"A period can be at most {MAX_PERIOD_DAYS} days.")
    if not 0 <= tolerance_pct <= 50:
        raise ReconciliationError("Tolerance must be between 0 and 50 per cent.")

    work, work_notes = load_work(company_id, project_id, period_from, period_to)
    result = reconcile_period(
        period_from=period_from,
        period_to=period_to,
        work=work,
        movements=load_movements(company_id, project_id, period_to),
        norms=load_norms(company_id, project_id),
        tolerance_pct=tolerance_pct,
    )
    result.notes = work_notes + result.notes

    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO reconciliation_runs"
            " (company_id, project_id, period_from, period_to, tolerance_pct, result,"
            "  flagged, created_by)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (
                company_id,
                project_id,
                period_from,
                period_to,
                tolerance_pct,
                result.model_dump_json(),
                result.flagged,
                created_by,
            ),
        )
        run_id = cur.fetchone()["id"]
        cur.execute(
            "INSERT INTO audit_log (company_id, actor, action, item_type, item_id, detail)"
            " VALUES (%s, %s, 'reconciliation.run', 'reconciliation_run', %s, %s)",
            (
                company_id,
                actor,
                run_id,
                json.dumps(
                    {
                        "project_id": str(project_id),
                        "from": period_from.isoformat(),
                        "to": period_to.isoformat(),
                        "flagged": result.flagged,
                    }
                ),
            ),
        )
    return run_id, result


# ------------------------------------------------------------------ render


def _q(x: float | None) -> str:
    return "-" if x is None else f"{x:g}"


def render_reconciliation(result: ReconciliationResult, *, project_name: str = "") -> str:
    """A reply a site engineer can read on a phone. Every number is from `result`."""
    head = "Material reconciliation"
    if project_name:
        head += f" - {project_name}"
    lines = [
        head,
        (
            f"{result.period_from.strftime('%d %b')} to {result.period_to.strftime('%d %b %Y')}, "
            f"tolerance +/-{result.tolerance_pct:g}%"
        ),
    ]

    if not result.lines and not result.unmatched_work:
        lines += [
            "",
            (
                "Nothing to reconcile yet: no quantified work or material issues are recorded "
                "for this period."
            ),
        ]
        return "\n".join(lines)

    flagged = [x for x in result.lines if x.status in ("excess", "shortfall")]
    if flagged:
        lines += ["", "Check these"]
        for x in flagged:
            word = "more" if x.status == "excess" else "less"
            lines.append(
                f"  - {x.material}: used {_q(x.actual)} {x.unit}, work needs "
                f"{_q(x.theoretical)} {x.unit} -> {_q(abs(x.variance or 0))} {x.unit} {word} "
                f"({x.variance_pct:+.2f}%, from {x.basis.replace('_', ' ')})"
            )

    ok = [x for x in result.lines if x.status == "ok"]
    if ok:
        lines += ["", "Within tolerance"]
        lines += [f"  - {x.material}: {_q(x.actual)} vs {_q(x.theoretical)} {x.unit}" for x in ok]

    no_actual = [x for x in result.lines if x.status == "no_actual"]
    if no_actual:
        lines += ["", "Needed by the work, but no issue or stock count recorded"]
        lines += [f"  - {x.material}: {_q(x.theoretical)} {x.unit}" for x in no_actual]

    no_norm = [x for x in result.lines if x.status == "no_norm"]
    if no_norm:
        lines += ["", "Used, but no consumption norm covers it"]
        lines += [f"  - {x.material}: {_q(x.actual)} {x.unit}" for x in no_norm]

    if result.unmatched_work:
        lines += ["", "Work not counted"]
        lines += [
            f"  - {u.activity} {u.quantity:g} {u.unit}".rstrip() + f": {u.reason}"
            for u in result.unmatched_work
        ]

    if result.notes:
        lines += ["", "Notes"]
        lines += [f"  - {n}" for n in result.notes]

    return "\n".join(lines)
