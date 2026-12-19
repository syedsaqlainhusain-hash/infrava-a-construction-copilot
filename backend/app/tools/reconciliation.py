"""Material reconciliation over recorded site data. Pure functions, no model calls.

`materials.py` holds the textbook formula over hand-entered numbers. This
module runs the same method over what the system actually recorded: work done
from the daily reports, material movements from site and the store, and the
company's own consumption norms.

    theoretical = sum over work done of (quantity x norm per unit of work)
    actual      = opening stock + received - closing stock, when both ends of
                  the period were counted; otherwise issued - returned
    variance    = actual - theoretical; positive means more was used than the
                  work justifies (possible wastage)

What it refuses to do, each of which would turn a gap into a confident number:

* **No fuzzy matching.** "Slab casting" matches a norm only if the norm's
  activity or one of its aliases is that name, ignoring case and spacing.
  Work that matches nothing is listed as unmatched, not assigned to the
  nearest-sounding norm.
* **No unit guessing.** Units are normalised ("cum", "m³" -> m3) and mass is
  converted exactly (kg, quintal, MT). Bags are never converted to kg, and a
  movement with no unit is left out and named, because 28 of an unknown unit
  is not 28 bags.
* **No actual without data.** A material with norms but no issues or counts
  is "no_actual", not zero consumption -- which would read as a 100 % saving.
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

DEFAULT_TOLERANCE_PCT = 3.0

# ----------------------------------------------------------------- units

_UNIT_SYNONYMS: dict[str, str] = {}
for canonical, names in {
    "bag": ["bag", "bags", "bgs", "bag(s)"],
    "m3": ["m3", "cum", "cu.m", "cu m", "cu.m.", "cubic metre", "cubic meter", "m³", "cmt"],
    "m2": ["m2", "sqm", "sq.m", "sq m", "sq.m.", "square metre", "square meter", "m²"],
    "m": ["m", "rm", "rmt", "running metre", "running meter", "metre", "meter"],
    "kg": ["kg", "kgs", "kilogram", "kilograms"],
    "quintal": ["quintal", "quintals", "qtl"],
    "MT": ["mt", "t", "tonne", "tonnes", "ton", "tons", "metric ton", "metric tonne"],
    "nos": ["nos", "no", "no.", "nos.", "number", "numbers", "pcs", "pieces", "piece"],
    "l": ["l", "litre", "litres", "liter", "liters", "ltr"],
    "brass": ["brass"],
}.items():
    for name in names:
        _UNIT_SYNONYMS[name] = canonical

# Every spelling of a unit that is recognised, for reading a BOQ.
UNIT_NAMES = frozenset(_UNIT_SYNONYMS)

# Exact conversions only. Kilograms per unit.
_MASS = {"kg": 1.0, "quintal": 100.0, "MT": 1000.0}


def normalize_unit(unit: str | None) -> str:
    """Canonical spelling of a unit. Unknown units are returned trimmed and lower-cased."""
    if not unit:
        return ""
    key = re.sub(r"\s+", " ", unit.strip().casefold())
    return _UNIT_SYNONYMS.get(key, key)


def convert(quantity: float, from_unit: str, to_unit: str) -> float | None:
    """Convert between units, or None if there is no exact conversion."""
    a, b = normalize_unit(from_unit), normalize_unit(to_unit)
    if not a or not b:
        return None
    if a == b:
        return quantity
    if a in _MASS and b in _MASS:
        return quantity * _MASS[a] / _MASS[b]
    return None


def name_key(name: str) -> str:
    """Case- and spacing-insensitive name. 'RCC  Slab' and 'rcc slab' are one."""
    return re.sub(r"\s+", " ", name.strip().casefold())


# ---------------------------------------------------------------- inputs


class Norm(BaseModel):
    """Material per unit of work, from the company's mix design or rate analysis."""

    id: str | None = None
    activity: str
    aliases: list[str] = Field(default_factory=list)
    material: str
    qty_per_unit: float = Field(ge=0)
    unit: str = ""  # of the material: bag, m3, kg
    work_unit: str = ""  # of the activity: m3, m2
    source: str = ""
    project_specific: bool = False

    def activity_keys(self) -> set[str]:
        return {name_key(self.activity), *(name_key(a) for a in self.aliases if a.strip())}


class WorkRecord(BaseModel):
    activity: str
    quantity: float = Field(ge=0)
    unit: str = ""
    on_date: date | None = None


class MovementRecord(BaseModel):
    movement: Literal["received", "issued", "returned", "stock_count"]
    material: str
    quantity: float
    unit: str = ""
    on_date: date


# ---------------------------------------------------------------- outputs

Status = Literal["ok", "excess", "shortfall", "no_norm", "no_actual"]
Basis = Literal["stock_count", "issued", "none"]


class MaterialLine(BaseModel):
    material: str
    unit: str
    theoretical: float | None
    actual: float | None
    basis: Basis
    opening: float | None = None
    received: float = 0.0
    issued: float = 0.0
    returned: float = 0.0
    closing: float | None = None
    variance: float | None = None
    variance_pct: float | None = None
    status: Status
    activities: list[str] = Field(default_factory=list)


class UnmatchedWork(BaseModel):
    activity: str
    quantity: float
    unit: str
    reason: str


class ReconciliationResult(BaseModel):
    period_from: date
    period_to: date
    tolerance_pct: float
    lines: list[MaterialLine] = Field(default_factory=list)
    unmatched_work: list[UnmatchedWork] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    flagged: int = 0


# ----------------------------------------------------------------- logic


def resolve_norms(norms: list[Norm]) -> list[Norm]:
    """A project's own norm replaces the company default for the same pair.

    Pair = (activity, material). A project with a different mix design must
    not have its cement counted against the company-wide figure as well.
    """
    chosen: dict[tuple[str, str], Norm] = {}
    for n in norms:
        key = (name_key(n.activity), name_key(n.material))
        current = chosen.get(key)
        if current is None or (n.project_specific and not current.project_specific):
            chosen[key] = n
    return list(chosen.values())


def _round(x: float) -> float:
    return round(x, 3)


def reconcile_period(
    *,
    period_from: date,
    period_to: date,
    work: list[WorkRecord],
    movements: list[MovementRecord],
    norms: list[Norm],
    tolerance_pct: float = DEFAULT_TOLERANCE_PCT,
) -> ReconciliationResult:
    """Reconcile one period. `movements` may include counts from before it.

    Stock counts: the opening is the latest count dated before the period, the
    closing is a count dated on its last day. Without both, actual consumption
    falls back to what was issued less what came back.
    """
    if period_to < period_from:
        raise ValueError("period_to is before period_from")

    result = ReconciliationResult(
        period_from=period_from, period_to=period_to, tolerance_pct=tolerance_pct
    )
    effective = resolve_norms(norms)
    # An alias names the activity, not one norm row: "slab casting" listed on
    # the cement norm of RCC M25 must also find its sand and aggregate norms.
    canonical: dict[str, str] = {}
    for n in effective:
        for key in n.activity_keys():
            canonical.setdefault(key, name_key(n.activity))
    by_activity: dict[str, list[Norm]] = defaultdict(list)
    for n in effective:
        by_activity[name_key(n.activity)].append(n)

    # ---- theoretical, per material, in the unit of the first norm seen
    theo: dict[str, float] = {}
    theo_unit: dict[str, str] = {}
    display: dict[str, str] = {}
    activities_for: dict[str, list[str]] = defaultdict(list)

    # Add up the work first: three slab pours are one quantity of slab work.
    totals: dict[tuple[str, str], list] = {}
    for w in work:
        if not (period_from <= (w.on_date or period_from) <= period_to):
            continue
        akey = name_key(w.activity)
        k = (canonical.get(akey, akey), normalize_unit(w.unit))
        if k not in totals:
            totals[k] = [w.activity.strip(), 0.0, w.unit.strip()]
        totals[k][1] += w.quantity

    for (akey, _), (activity, quantity, unit) in totals.items():
        quantity = _round(quantity)
        matched = by_activity.get(akey)
        if not matched:
            result.unmatched_work.append(
                UnmatchedWork(
                    activity=activity,
                    quantity=quantity,
                    unit=unit,
                    reason="No consumption norm for this activity.",
                )
            )
            continue
        for n in matched:
            qty = quantity
            if n.work_unit:
                converted = convert(quantity, unit, n.work_unit)
                if converted is None:
                    result.unmatched_work.append(
                        UnmatchedWork(
                            activity=activity,
                            quantity=quantity,
                            unit=unit,
                            reason=(
                                f"Reported in '{unit or 'no unit'}' but the {n.material} norm "
                                f"is per {n.work_unit}."
                            ),
                        )
                    )
                    continue
                qty = converted
            mkey = name_key(n.material)
            amount = qty * n.qty_per_unit
            if mkey not in theo:
                theo[mkey] = 0.0
                theo_unit[mkey] = n.unit
                display[mkey] = n.material.strip()
            elif normalize_unit(n.unit) != normalize_unit(theo_unit[mkey]):
                converted = convert(amount, n.unit, theo_unit[mkey])
                if converted is None:
                    result.notes.append(
                        f"{n.material}: the norm for {activity} is in {n.unit or 'no unit'}, "
                        f"other norms in {theo_unit[mkey] or 'no unit'}; left out of the total."
                    )
                    continue
                amount = converted
            theo[mkey] += amount
            if activity not in activities_for[mkey]:
                activities_for[mkey].append(activity)

    # ---- actual, per material
    flows: dict[str, dict] = {}
    for m in movements:
        mkey = name_key(m.material)
        f = flows.setdefault(
            mkey,
            {
                "unit": theo_unit.get(mkey) or m.unit,
                "received": 0.0,
                "issued": 0.0,
                "returned": 0.0,
                "opening": None,  # (date, qty)
                "closing": None,
            },
        )
        display.setdefault(mkey, m.material.strip())
        qty = convert(m.quantity, m.unit, f["unit"])
        if qty is None:
            result.notes.append(
                f"{m.material} {m.movement} of {m.quantity:g} {m.unit or '(no unit)'} on "
                f"{m.on_date.isoformat()} could not be compared with "
                f"{f['unit'] or '(no unit)'}; left out."
            )
            continue
        if m.movement == "stock_count":
            if m.on_date < period_from:
                if f["opening"] is None or m.on_date >= f["opening"][0]:
                    f["opening"] = (m.on_date, qty)
            elif m.on_date == period_to:
                f["closing"] = (m.on_date, qty)
            continue
        if not (period_from <= m.on_date <= period_to):
            continue
        f[m.movement] += qty

    # ---- compare
    for mkey in sorted(set(theo) | set(flows), key=lambda k: display.get(k, k)):
        f = flows.get(mkey)
        theoretical = _round(theo[mkey]) if mkey in theo else None
        unit = theo_unit.get(mkey) or (f["unit"] if f else "")
        line = MaterialLine(
            material=display.get(mkey, mkey),
            unit=unit,
            theoretical=theoretical,
            actual=None,
            basis="none",
            status="no_actual",
            activities=activities_for.get(mkey, []),
        )
        if f:
            line.received = _round(f["received"])
            line.issued = _round(f["issued"])
            line.returned = _round(f["returned"])
            if f["opening"] is not None and f["closing"] is not None:
                line.opening = _round(f["opening"][1])
                line.closing = _round(f["closing"][1])
                line.actual = _round(line.opening + line.received - line.closing)
                line.basis = "stock_count"
            elif line.issued or line.returned:
                line.actual = _round(line.issued - line.returned)
                line.basis = "issued"

        if theoretical is None:
            if line.actual is None:
                continue  # only deliveries: nothing to reconcile
            line.status = "no_norm"
        elif line.actual is None:
            line.status = "no_actual"
        else:
            line.variance = _round(line.actual - theoretical)
            if theoretical:
                line.variance_pct = round(line.variance / theoretical * 100, 2)
                if abs(line.variance_pct) <= tolerance_pct:
                    line.status = "ok"
                else:
                    line.status = "excess" if line.variance_pct > 0 else "shortfall"
            else:
                line.status = "excess" if line.actual > 0 else "ok"
        result.lines.append(line)

    result.flagged = sum(1 for line in result.lines if line.status in ("excess", "shortfall"))
    if result.unmatched_work and any(line.status == "excess" for line in result.lines):
        # Work that matched no norm adds nothing to "needed", so an excess may
        # be material that went into it. Said first, because it changes how
        # every flag above it should be read.
        result.notes.insert(
            0,
            f"{len(result.unmatched_work)} work item(s) could not be counted (see 'Work not "
            "counted'), so the quantities the work needs are understated. An excess may be "
            "material used in that work: add the missing norm or alias and run again before "
            "treating it as wastage.",
        )
    return result


def stock_on_hand(movements: list[MovementRecord], as_of: date) -> dict[str, dict]:
    """Book stock per material: last count, plus receipts and returns, less issues since.

    Without any count, the balance is received + returned - issued from the
    first record. Units follow the first movement of each material; anything
    that cannot be converted exactly is counted in `excluded`.
    """
    out: dict[str, dict] = {}
    # A count is taken at the end of its day, as in reconcile_period: the
    # day's receipts and issues happen before it.
    ordered = sorted(movements, key=lambda m: (m.on_date, m.movement == "stock_count"))
    for m in ordered:
        if m.on_date > as_of:
            continue
        key = name_key(m.material)
        s = out.setdefault(
            key,
            {
                "material": m.material.strip(),
                "unit": m.unit,
                "balance": 0.0,
                "last_count_date": None,
                "excluded": 0,
            },
        )
        qty = convert(m.quantity, m.unit, s["unit"])
        if qty is None:
            s["excluded"] += 1
            continue
        if m.movement == "stock_count":
            s["balance"] = qty
            s["last_count_date"] = m.on_date
        elif m.movement == "issued":
            s["balance"] -= qty
        else:  # received, returned
            s["balance"] += qty
    for s in out.values():
        s["balance"] = _round(s["balance"])
    return out
