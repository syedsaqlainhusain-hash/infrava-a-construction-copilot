"""Material reconciliation: theoretical vs actual consumption. Pure functions, no model calls.

theoretical = sum(work quantity x consumption norm) for each material
actual      = opening stock + received - closing stock   (or issued, when stock isn't counted)
variance    = actual - theoretical; positive = more used than the work justifies (possible wastage)

Norms MUST come from the company's mix designs / rate analysis (e.g. CPWD analysis of rates).
EXAMPLE_NORMS below are placeholders for tests and demos only.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Literal

from pydantic import BaseModel, Field

# Placeholder norms: material quantity per unit of work. Replace with real project norms.
EXAMPLE_NORMS: dict[str, dict[str, float]] = {
    # activity code -> {material: quantity per unit of work}
    "RCC_M25_m3": {"cement_bags": 8.0, "sand_m3": 0.42, "aggregate_m3": 0.84},
    "BRICKWORK_230_m3": {"bricks_nos": 500.0, "cement_bags": 1.3, "sand_m3": 0.3},
    "PLASTER_12MM_m2": {"cement_bags": 0.1, "sand_m3": 0.015},
}


class WorkDone(BaseModel):
    activity: str  # key into the norms table
    quantity: float = Field(ge=0)


class MaterialStock(BaseModel):
    material: str
    opening: float | None = None
    received: float = 0.0
    closing: float | None = None
    issued: float | None = None  # used when opening/closing stock isn't counted

    def actual_consumption(self) -> float:
        if self.opening is not None and self.closing is not None:
            return self.opening + self.received - self.closing
        if self.issued is not None:
            return self.issued
        raise ValueError(f"{self.material}: need opening+closing stock or an issued quantity")


class ReconciliationRow(BaseModel):
    material: str
    theoretical: float
    actual: float
    variance: float
    variance_pct: float | None
    status: Literal["ok", "excess", "shortfall", "no_norm"]


class UnknownActivityError(KeyError):
    pass


def theoretical_consumption(
    work: list[WorkDone], norms: dict[str, dict[str, float]]
) -> dict[str, float]:
    totals: dict[str, float] = defaultdict(float)
    for item in work:
        if item.activity not in norms:
            raise UnknownActivityError(f"No consumption norm for activity '{item.activity}'")
        for material, per_unit in norms[item.activity].items():
            totals[material] += item.quantity * per_unit
    return {m: round(q, 3) for m, q in totals.items()}


def reconcile(
    work: list[WorkDone],
    stock: list[MaterialStock],
    norms: dict[str, dict[str, float]],
    tolerance_pct: float = 3.0,
) -> list[ReconciliationRow]:
    """Compare actual consumption with theoretical. Flags beyond +/- tolerance_pct."""
    theo = theoretical_consumption(work, norms)
    rows: list[ReconciliationRow] = []
    for s in stock:
        actual = round(s.actual_consumption(), 3)
        if s.material not in theo:
            rows.append(
                ReconciliationRow(
                    material=s.material,
                    theoretical=0.0,
                    actual=actual,
                    variance=actual,
                    variance_pct=None,
                    status="no_norm",
                )
            )
            continue
        t = theo[s.material]
        variance = round(actual - t, 3)
        pct = round(variance / t * 100, 2) if t else None
        if pct is None or abs(pct) <= tolerance_pct:
            status = "ok"
        elif pct > 0:
            status = "excess"
        else:
            status = "shortfall"
        rows.append(
            ReconciliationRow(
                material=s.material,
                theoretical=t,
                actual=actual,
                variance=variance,
                variance_pct=pct,
                status=status,
            )
        )
    return rows
