"""Materials: norms, store entries, stock, and reconciliation.

Who may write what is in app/permissions.py. Reading is open to anyone in the
company; the row-level security policies already confine it to the company.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field

from app.agents.materials import (
    ReconciliationError,
    load_movements,
    render_reconciliation,
    run_reconciliation,
)
from app.agents.site_report import site_date
from app.api.deps import CurrentUser, project_or_404
from app.db.session import tenant
from app.ingest.tables import TableError, read_sheets, records, to_number
from app.permissions import PLANNERS, STORE, require
from app.tools.reconciliation import (
    DEFAULT_TOLERANCE_PCT,
    ReconciliationResult,
    normalize_unit,
    stock_on_hand,
)

router = APIRouter(tags=["materials"])

MAX_IMPORT_BYTES = 8 * 1024 * 1024


# ------------------------------------------------------------------ norms


class NormIn(BaseModel):
    activity: str = Field(min_length=1, max_length=200)
    aliases: list[str] = Field(default_factory=list)
    material: str = Field(min_length=1, max_length=200)
    qty_per_unit: Decimal = Field(ge=0)
    unit: str = Field(min_length=1, max_length=30)
    work_unit: str = Field(default="", max_length=30)
    source: str = Field(default="", max_length=500)


class NormOut(NormIn):
    id: str
    scope: Literal["project", "company"]


class NormsIn(BaseModel):
    norms: list[NormIn] = Field(min_length=1, max_length=2000)
    # "company" makes them the default for every project of the company.
    scope: Literal["project", "company"] = "project"


def _upsert_norms(company_id: UUID, project_id: UUID | None, norms: list[NormIn]) -> int:
    with tenant(company_id) as conn, conn.cursor() as cur:
        for n in norms:
            cur.execute(
                "INSERT INTO consumption_norms"
                " (company_id, project_id, activity, aliases, material, qty_per_unit, unit,"
                "  work_unit, source)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)"
                " ON CONFLICT (company_id,"
                "   coalesce(project_id, '00000000-0000-0000-0000-000000000000'::uuid),"
                "   lower(activity), lower(material))"
                " DO UPDATE SET qty_per_unit = EXCLUDED.qty_per_unit, unit = EXCLUDED.unit,"
                "   work_unit = EXCLUDED.work_unit, source = EXCLUDED.source,"
                "   aliases = EXCLUDED.aliases, activity = EXCLUDED.activity,"
                "   material = EXCLUDED.material",
                (
                    company_id,
                    project_id,
                    n.activity.strip(),
                    [a.strip() for a in n.aliases if a.strip()],
                    n.material.strip(),
                    n.qty_per_unit,
                    n.unit.strip(),
                    n.work_unit.strip(),
                    n.source.strip() or None,
                ),
            )
    return len(norms)


@router.get("/projects/{project_id}/norms", response_model=list[NormOut])
def list_norms(project_id: UUID, user: CurrentUser) -> list[NormOut]:
    project_or_404(user.company_id, project_id)
    with tenant(user.company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT * FROM consumption_norms WHERE project_id = %s OR project_id IS NULL"
            " ORDER BY activity, material, project_id NULLS LAST",
            (project_id,),
        )
        rows = cur.fetchall()
    return [
        NormOut(
            id=str(r["id"]),
            activity=r["activity"],
            aliases=list(r["aliases"] or []),
            material=r["material"],
            qty_per_unit=r["qty_per_unit"],
            unit=r["unit"] or "",
            work_unit=r["work_unit"] or "",
            source=r["source"] or "",
            scope="project" if r["project_id"] else "company",
        )
        for r in rows
    ]


@router.put("/projects/{project_id}/norms")
def put_norms(project_id: UUID, body: NormsIn, user: CurrentUser) -> dict:
    """Add or update norms. The same (activity, material) pair replaces the old figure."""
    project_or_404(user.company_id, project_id)
    if body.scope == "company":
        from app.permissions import require_admin

        require_admin(user.company_id, user.user_id, "set company-wide norms")
    else:
        require(user.company_id, user.user_id, project_id, PLANNERS, "set consumption norms")
    n = _upsert_norms(user.company_id, project_id if body.scope == "project" else None, body.norms)
    return {"saved": n}


NORM_COLUMNS = {
    "activity": {"activity", "item", "work", "work item", "activity name"},
    "aliases": {"aliases", "also called", "other names", "alias"},
    "material": {"material", "material name"},
    "qty_per_unit": {
        "qty per unit",
        "quantity per unit",
        "norm",
        "consumption",
        "qty unit",
        "coefficient",
        "constant",
        "per unit",
    },
    "unit": {"unit", "material unit"},
    "work_unit": {"work unit", "per", "activity unit", "unit of work"},
    "source": {"source", "reference", "ref", "basis"},
}


@router.post("/projects/{project_id}/norms/import")
async def import_norms(
    project_id: UUID,
    user: CurrentUser,
    file: Annotated[UploadFile, File()],
    scope: Annotated[Literal["project", "company"], Form()] = "project",
) -> dict:
    """Norms from a spreadsheet: activity, material, qty per unit, unit, work unit, source.

    Every row must be complete; the import is all or nothing, and the errors
    name the spreadsheet rows to fix.
    """
    project_or_404(user.company_id, project_id)
    if scope == "company":
        from app.permissions import require_admin

        require_admin(user.company_id, user.user_id, "set company-wide norms")
    else:
        require(user.company_id, user.user_id, project_id, PLANNERS, "import consumption norms")
    data = await file.read()
    if len(data) > MAX_IMPORT_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "File is larger than 8 MB.")
    try:
        sheet = read_sheets(data, file.filename or "norms.xlsx")[0]
        rows, _, _ = records(sheet, NORM_COLUMNS, {"activity", "material", "qty_per_unit", "unit"})
    except (TableError, IndexError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc

    norms: list[NormIn] = []
    errors: list[str] = []
    for rec in rows:
        qty = to_number(rec.get("qty_per_unit", ""))
        if (
            qty is None
            or qty < 0
            or not rec.get("activity")
            or not rec.get("material")
            or not rec.get("unit")
        ):
            errors.append(f"row {rec['_row']}")
            continue
        norms.append(
            NormIn(
                activity=rec["activity"],
                aliases=[
                    a for a in rec.get("aliases", "").replace(";", ",").split(",") if a.strip()
                ],
                material=rec["material"],
                qty_per_unit=qty,
                unit=rec["unit"],
                work_unit=rec.get("work_unit", ""),
                source=rec.get("source", ""),
            )
        )
    if errors:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Incomplete or non-numeric norm in "
            + ", ".join(errors[:20])
            + ". Nothing was imported.",
        )
    if not norms:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "No norms found in the file.")
    n = _upsert_norms(user.company_id, project_id if scope == "project" else None, norms)
    return {"saved": n}


@router.delete("/projects/{project_id}/norms/{norm_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_norm(project_id: UUID, norm_id: UUID, user: CurrentUser) -> None:
    project_or_404(user.company_id, project_id)
    with tenant(user.company_id) as conn, conn.cursor() as cur:
        cur.execute("SELECT project_id FROM consumption_norms WHERE id = %s", (norm_id,))
        row = cur.fetchone()
    if row is None or (row["project_id"] and row["project_id"] != project_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Norm not found.")
    if row["project_id"] is None:
        from app.permissions import require_admin

        require_admin(user.company_id, user.user_id, "delete a company-wide norm")
    else:
        require(user.company_id, user.user_id, project_id, PLANNERS, "delete consumption norms")
    with tenant(user.company_id) as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM consumption_norms WHERE id = %s", (norm_id,))


# -------------------------------------------------------------- movements


class MovementIn(BaseModel):
    movement: Literal["received", "issued", "returned", "stock_count"]
    material: str = Field(min_length=1, max_length=200)
    quantity: Decimal = Field(ge=0)
    unit: str = Field(min_length=1, max_length=30)
    on_date: date
    challan_no: str | None = Field(default=None, max_length=100)


class MovementOut(MovementIn):
    id: str
    source: Literal["site_update", "manual"]


@router.get("/projects/{project_id}/materials/movements", response_model=list[MovementOut])
def list_movements(
    project_id: UUID,
    user: CurrentUser,
    date_from: date | None = None,
    date_to: date | None = None,
    material: str | None = None,
) -> list[MovementOut]:
    project_or_404(user.company_id, project_id)
    with tenant(user.company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT * FROM material_movements WHERE project_id = %s"
            " AND (%s::date IS NULL OR on_date >= %s)"
            " AND (%s::date IS NULL OR on_date <= %s)"
            " AND (%s::text IS NULL OR lower(material) = lower(%s))"
            " ORDER BY on_date DESC, created_at DESC LIMIT 1000",
            (project_id, date_from, date_from, date_to, date_to, material, material),
        )
        rows = cur.fetchall()
    return [
        MovementOut(
            id=str(r["id"]),
            movement=r["movement"],
            material=r["material"],
            quantity=r["quantity"],
            unit=r["unit"],
            on_date=r["on_date"],
            challan_no=r["challan_no"],
            source="site_update" if r["source_update_id"] else "manual",
        )
        for r in rows
    ]


@router.post(
    "/projects/{project_id}/materials/movements",
    response_model=list[MovementOut],
    status_code=status.HTTP_201_CREATED,
)
def add_movements(project_id: UUID, body: list[MovementIn], user: CurrentUser) -> list[MovementOut]:
    """Store entries typed in by the store: receipts, issues, returns, stock counts."""
    project_or_404(user.company_id, project_id)
    require(user.company_id, user.user_id, project_id, STORE, "record store entries")
    if not body or len(body) > 500:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Send 1 to 500 entries.")
    out: list[MovementOut] = []
    with tenant(user.company_id) as conn, conn.cursor() as cur:
        for m in body:
            cur.execute(
                "INSERT INTO material_movements"
                " (company_id, project_id, movement, material, quantity, unit, challan_no,"
                "  on_date, entered_by)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (
                    user.company_id,
                    project_id,
                    m.movement,
                    m.material.strip(),
                    m.quantity,
                    m.unit.strip(),
                    m.challan_no,
                    m.on_date,
                    user.user_id,
                ),
            )
            out.append(MovementOut(id=str(cur.fetchone()["id"]), source="manual", **m.model_dump()))
    return out


@router.delete(
    "/projects/{project_id}/materials/movements/{movement_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_movement(project_id: UUID, movement_id: UUID, user: CurrentUser) -> None:
    """Remove a manual entry. Entries from site updates are corrected at the source."""
    project_or_404(user.company_id, project_id)
    require(user.company_id, user.user_id, project_id, STORE, "delete store entries")
    with tenant(user.company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "DELETE FROM material_movements"
            " WHERE id = %s AND project_id = %s AND source_update_id IS NULL",
            (movement_id, project_id),
        )
        if cur.rowcount != 1:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                "No manual entry with that id. Entries from site updates cannot be deleted here.",
            )


class StockOut(BaseModel):
    material: str
    unit: str
    balance: float
    last_count_date: date | None
    excluded: int


@router.get("/projects/{project_id}/materials/stock", response_model=list[StockOut])
def stock(project_id: UUID, user: CurrentUser, as_of: date | None = None) -> list[StockOut]:
    """Book stock per material, from the last count and the movements since."""
    project_or_404(user.company_id, project_id)
    as_of = as_of or site_date()
    balances = stock_on_hand(load_movements(user.company_id, project_id, as_of), as_of)
    return [
        StockOut(
            material=s["material"],
            unit=normalize_unit(s["unit"]) or s["unit"],
            balance=s["balance"],
            last_count_date=s["last_count_date"],
            excluded=s["excluded"],
        )
        for s in sorted(balances.values(), key=lambda s: s["material"].casefold())
    ]


# ---------------------------------------------------------- reconciliation


class ReconcileRunIn(BaseModel):
    date_from: date | None = None
    date_to: date | None = None
    tolerance_pct: float = Field(default=DEFAULT_TOLERANCE_PCT, ge=0, le=50)


class RunOut(BaseModel):
    id: str
    created_at: str | None = None
    result: ReconciliationResult
    text: str


class RunSummary(BaseModel):
    id: str
    period_from: date
    period_to: date
    flagged: int
    created_at: str


@router.post("/projects/{project_id}/materials/reconcile", response_model=RunOut)
def reconcile_project(project_id: UUID, body: ReconcileRunIn, user: CurrentUser) -> RunOut:
    """Reconcile a period (default: month to date) from recorded data and stored norms."""
    project = project_or_404(user.company_id, project_id)
    try:
        run_id, result = run_reconciliation(
            user.company_id,
            project_id,
            period_from=body.date_from,
            period_to=body.date_to,
            tolerance_pct=body.tolerance_pct,
            created_by=user.user_id,
            actor=f"user:{user.user_id}",
        )
    except ReconciliationError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return RunOut(
        id=str(run_id),
        result=result,
        text=render_reconciliation(result, project_name=project["name"]),
    )


@router.get("/projects/{project_id}/materials/reconciliations", response_model=list[RunSummary])
def list_runs(project_id: UUID, user: CurrentUser) -> list[RunSummary]:
    project_or_404(user.company_id, project_id)
    with tenant(user.company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, period_from, period_to, flagged, created_at FROM reconciliation_runs"
            " WHERE project_id = %s ORDER BY created_at DESC LIMIT 100",
            (project_id,),
        )
        rows = cur.fetchall()
    return [
        RunSummary(
            id=str(r["id"]),
            period_from=r["period_from"],
            period_to=r["period_to"],
            flagged=r["flagged"],
            created_at=r["created_at"].isoformat(),
        )
        for r in rows
    ]


@router.get("/projects/{project_id}/materials/reconciliations/{run_id}", response_model=RunOut)
def read_run(project_id: UUID, run_id: UUID, user: CurrentUser) -> RunOut:
    project = project_or_404(user.company_id, project_id)
    with tenant(user.company_id) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, result, created_at FROM reconciliation_runs"
            " WHERE id = %s AND project_id = %s",
            (run_id, project_id),
        )
        row = cur.fetchone()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Run not found.")
    result = ReconciliationResult.model_validate(row["result"])
    return RunOut(
        id=str(row["id"]),
        created_at=row["created_at"].isoformat(),
        result=result,
        text=render_reconciliation(result, project_name=project["name"]),
    )
