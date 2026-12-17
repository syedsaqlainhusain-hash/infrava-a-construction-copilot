"""Plan quantities, the BOQ, and the drawing register.

These are the reference data the agents compare against: the plan for the
daily report, the BOQ for quantities and rates, the register for which
revision of a drawing is current. All of it is entered by people or read from
their spreadsheets in code; none of it is produced by a model.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, HTTPException, UploadFile, status
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, project_or_404
from app.db.session import tenant
from app.ingest.boq import BoqItem
from app.ingest.tables import TableError, read_sheets, records, to_date, to_number
from app.permissions import PLANNERS, require

router = APIRouter(tags=["planning"])

MAX_IMPORT_BYTES = 8 * 1024 * 1024


# -------------------------------------------------------------------- plan


class PlanRowIn(BaseModel):
    on_date: date
    activity: str = Field(min_length=1, max_length=200)
    quantity: Decimal = Field(ge=0)
    unit: str = Field(default="", max_length=30)


class PlanRowOut(PlanRowIn):
    id: str


def _upsert_plan(company_id: UUID, project_id: UUID, rows: list[PlanRowIn]) -> int:
    with tenant(company_id) as conn, conn.cursor() as cur:
        for r in rows:
            cur.execute(
                "INSERT INTO plan_quantities (company_id, project_id, on_date, activity, quantity,"
                " unit) VALUES (%s, %s, %s, %s, %s, %s)"
                " ON CONFLICT (project_id, on_date, activity)"
                " DO UPDATE SET quantity = EXCLUDED.quantity, unit = EXCLUDED.unit",
                (company_id, project_id, r.on_date, r.activity.strip(), r.quantity, r.unit.strip()),
            )
    return len(rows)


@router.get("/projects/{project_id}/plan", response_model=list[PlanRowOut])
def list_plan(
    project_id: UUID, user: CurrentUser, date_from: date | None = None, date_to: date | None = None
) -> list[PlanRowOut]:
    project_or_404(user.company_id, project_id)
    with tenant(user.company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT * FROM plan_quantities WHERE project_id = %s"
            " AND (%s::date IS NULL OR on_date >= %s) AND (%s::date IS NULL OR on_date <= %s)"
            " ORDER BY on_date, activity LIMIT 5000",
            (project_id, date_from, date_from, date_to, date_to),
        )
        rows = cur.fetchall()
    return [
        PlanRowOut(
            id=str(r["id"]),
            on_date=r["on_date"],
            activity=r["activity"],
            quantity=r["quantity"],
            unit=r["unit"],
        )
        for r in rows
    ]


@router.put("/projects/{project_id}/plan")
def put_plan(project_id: UUID, body: list[PlanRowIn], user: CurrentUser) -> dict:
    """Set planned quantities. The same day and activity replaces the old figure."""
    project_or_404(user.company_id, project_id)
    require(user.company_id, user.user_id, project_id, PLANNERS, "set the plan")
    if not body or len(body) > 5000:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Send 1 to 5000 rows.")
    return {"saved": _upsert_plan(user.company_id, project_id, body)}


PLAN_COLUMNS = {
    "on_date": {"date", "on date", "day", "plan date"},
    "activity": {"activity", "work", "item", "description", "activity name"},
    "quantity": {"qty", "quantity", "planned qty", "planned quantity", "plan qty", "target"},
    "unit": {"unit", "uom", "units"},
}


@router.post("/projects/{project_id}/plan/import")
async def import_plan(
    project_id: UUID, user: CurrentUser, file: Annotated[UploadFile, File()]
) -> dict:
    """Plan from a spreadsheet with date, activity, quantity and unit columns. All or nothing."""
    project_or_404(user.company_id, project_id)
    require(user.company_id, user.user_id, project_id, PLANNERS, "import the plan")
    data = await file.read()
    if len(data) > MAX_IMPORT_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "File is larger than 8 MB.")
    try:
        sheet = read_sheets(data, file.filename or "plan.xlsx")[0]
        rows, _, _ = records(sheet, PLAN_COLUMNS, {"on_date", "activity", "quantity"})
    except (TableError, IndexError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    plan: list[PlanRowIn] = []
    bad: list[str] = []
    for rec in rows:
        on_date, qty = to_date(rec.get("on_date", "")), to_number(rec.get("quantity", ""))
        if on_date is None or qty is None or qty < 0 or not rec.get("activity"):
            bad.append(f"row {rec['_row']}")
            continue
        plan.append(
            PlanRowIn(
                on_date=on_date, activity=rec["activity"], quantity=qty, unit=rec.get("unit", "")
            )
        )
    if bad:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Unreadable date or quantity in " + ", ".join(bad[:20]) + ". Nothing was imported.",
        )
    if not plan:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "No plan rows found.")
    return {"saved": _upsert_plan(user.company_id, project_id, plan)}


# --------------------------------------------------------------------- BOQ


class BoqItemOut(BaseModel):
    id: str
    item_code: str
    description: str
    unit: str
    quantity: Decimal
    rate_inr: Decimal | None
    amount_inr: Decimal | None
    sheet: str | None
    row_number: int | None
    document_id: str | None


def store_boq(company_id: UUID, project_id: UUID, document_id: UUID, items: list[BoqItem]) -> int:
    """Replace this document's BOQ rows. Re-importing a revised BOQ does not double it."""
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM boq_items WHERE document_id = %s", (document_id,))
        cur.executemany(
            "INSERT INTO boq_items (company_id, project_id, document_id, item_code, description,"
            " unit, quantity, rate_inr, amount_inr, sheet, row_number)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            [
                (
                    company_id,
                    project_id,
                    document_id,
                    i.item_code,
                    i.description,
                    i.unit,
                    i.quantity,
                    i.rate_inr,
                    i.amount_inr,
                    i.sheet,
                    i.row_number,
                )
                for i in items
            ],
        )
    return len(items)


@router.get("/projects/{project_id}/boq", response_model=list[BoqItemOut])
def list_boq(project_id: UUID, user: CurrentUser, q: str | None = None) -> list[BoqItemOut]:
    project_or_404(user.company_id, project_id)
    with tenant(user.company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT * FROM boq_items WHERE project_id = %s"
            " AND (%s::text IS NULL OR description ILIKE %s OR item_code ILIKE %s)"
            " ORDER BY sheet NULLS FIRST, row_number NULLS LAST, item_code LIMIT 5000",
            (project_id, q, f"%{q}%", f"%{q}%"),
        )
        rows = cur.fetchall()
    return [
        BoqItemOut(
            id=str(r["id"]),
            item_code=r["item_code"],
            description=r["description"],
            unit=r["unit"],
            quantity=r["quantity"],
            rate_inr=r["rate_inr"],
            amount_inr=r["amount_inr"],
            sheet=r["sheet"],
            row_number=r["row_number"],
            document_id=str(r["document_id"]) if r["document_id"] else None,
        )
        for r in rows
    ]


class BoqSummary(BaseModel):
    items: int
    # Sum of the amounts written in the sheet, computed here (rule 1). Items
    # with no amount are counted separately, never multiplied out.
    total_amount_inr: Decimal
    items_without_amount: int


@router.get("/projects/{project_id}/boq/summary", response_model=BoqSummary)
def boq_summary(project_id: UUID, user: CurrentUser) -> BoqSummary:
    project_or_404(user.company_id, project_id)
    with tenant(user.company_id) as conn, conn.cursor() as cur:
        cur.execute("SELECT amount_inr FROM boq_items WHERE project_id = %s", (project_id,))
        amounts = [r["amount_inr"] for r in cur.fetchall()]
    return BoqSummary(
        items=len(amounts),
        total_amount_inr=sum((a for a in amounts if a is not None), Decimal(0)),
        items_without_amount=sum(1 for a in amounts if a is None),
    )


# --------------------------------------------------------- drawing register


class DrawingOut(BaseModel):
    id: str
    drawing_number: str
    title: str | None
    revision: str
    revision_date: date | None
    status: str
    document_id: str


def register_drawing(
    company_id: UUID,
    project_id: UUID,
    document_id: UUID,
    *,
    drawing_number: str,
    revision: str,
    title: str | None = None,
    revision_date: date | None = None,
) -> None:
    """Add a revision to the register; earlier revisions of the number become superseded."""
    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE drawing_register SET status = 'superseded'"
            " WHERE project_id = %s AND lower(drawing_number) = lower(%s) AND status = 'current'",
            (project_id, drawing_number.strip()),
        )
        cur.execute(
            "INSERT INTO drawing_register (company_id, project_id, document_id, drawing_number,"
            " title, revision, revision_date, status)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, 'current')",
            (
                company_id,
                project_id,
                document_id,
                drawing_number.strip(),
                title,
                revision.strip(),
                revision_date,
            ),
        )


@router.get("/projects/{project_id}/drawings", response_model=list[DrawingOut])
def list_drawings(
    project_id: UUID, user: CurrentUser, include_superseded: bool = False
) -> list[DrawingOut]:
    project_or_404(user.company_id, project_id)
    with tenant(user.company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT * FROM drawing_register WHERE project_id = %s"
            " AND (%s OR status = 'current') ORDER BY drawing_number, status, revision DESC",
            (project_id, include_superseded),
        )
        rows = cur.fetchall()
    return [
        DrawingOut(
            id=str(r["id"]),
            drawing_number=r["drawing_number"],
            title=r["title"],
            revision=r["revision"],
            revision_date=r["revision_date"],
            status=r["status"],
            document_id=str(r["document_id"]),
        )
        for r in rows
    ]
