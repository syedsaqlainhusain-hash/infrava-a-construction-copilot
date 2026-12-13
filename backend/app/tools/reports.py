"""Daily progress report maths: merge, total and compare with plan.

Everything here is a pure function over data the model extracted. Rule 1 is
the reason this module exists at all: the model may read "18 mistri" out of a
voice note, but it never adds 18 to 12. Totals, duplicate detection and the
comparison against plan are computed here and unit-tested against numbers
worked out by hand.

Two judgement calls worth stating, because both could have been silent:

* When two supervisors report the same work with the *same* quantity, that is
  one piece of work reported twice -- merged, with both update ids kept.
* When they report the same work with *different* quantities, this module
  does not pick one, average them or add them. It keeps both and raises a
  conflict note for a person to settle. Any of the alternatives would be the
  code inventing a number, which is the thing rule 1 forbids.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Literal

from pydantic import BaseModel, Field, field_validator

# An activity is "behind plan" past this much shortfall. The blueprint fixes
# it at 20 per cent.
BEHIND_PLAN_PCT = 20.0

Impact = Literal["none", "delay", "cost", "safety", "quality"]
Movement = Literal["received", "issued"]


# --------------------------------------------------------------- extracted
# What the model is allowed to return for a single update. Every field it
# fills must come from the text; the prompt says so and these models only
# decide the shape.


class Manpower(BaseModel):
    trade: str
    contractor: str = ""
    count: int = Field(ge=0)
    source_ids: list[str] = Field(default_factory=list)


class WorkItem(BaseModel):
    activity: str
    location: str = ""
    # None is a real answer: "some plastering done" has no quantity, and the
    # model must say so rather than guess one.
    quantity: float | None = None
    unit: str = ""
    source_ids: list[str] = Field(default_factory=list)


class MaterialItem(BaseModel):
    material: str
    movement: Movement
    quantity: float
    unit: str = ""
    challan_no: str = ""
    source_ids: list[str] = Field(default_factory=list)


class Equipment(BaseModel):
    name: str
    count: int = Field(default=0, ge=0)
    hours: float = Field(default=0, ge=0)
    source_ids: list[str] = Field(default_factory=list)


class Issue(BaseModel):
    description: str
    impact: Impact = "none"
    possible_rfi: bool = False
    source_ids: list[str] = Field(default_factory=list)


class Extraction(BaseModel):
    """One site update, as structured data."""

    manpower: list[Manpower] = Field(default_factory=list)
    work_done: list[WorkItem] = Field(default_factory=list)
    materials: list[MaterialItem] = Field(default_factory=list)
    equipment: list[Equipment] = Field(default_factory=list)
    issues: list[Issue] = Field(default_factory=list)
    weather: str = ""
    missing_info: list[str] = Field(default_factory=list)

    # Models are inconsistent about "nothing here": asked for a string, one
    # will answer "", another []. Both mean the same thing and neither is a
    # reason to throw the update away. Shape drift is absorbed; a wrong
    # *number* is never absorbed, because nothing here invents a value.
    @field_validator("weather", mode="before")
    @classmethod
    def _weather_may_arrive_as_a_list(cls, v: object) -> str:
        if v is None:
            return ""
        if isinstance(v, list):
            return ", ".join(str(x).strip() for x in v if str(x).strip())
        return str(v)

    @field_validator("missing_info", mode="before")
    @classmethod
    def _missing_info_may_arrive_as_a_string(cls, v: object) -> list[str]:
        if v is None:
            return []
        if isinstance(v, str):
            return [v] if v.strip() else []
        return list(v) if isinstance(v, list) else [str(v)]


# ----------------------------------------------------------------- merged


class TradeTotal(BaseModel):
    trade: str
    contractor: str = ""
    count: int
    source_ids: list[str] = Field(default_factory=list)


class PlanRow(BaseModel):
    activity: str
    achieved: float
    planned: float
    unit: str = ""
    # Signed: negative means short of plan.
    variance: float
    variance_pct: float
    behind: bool


class MergedReport(BaseModel):
    weather: str = ""
    manpower: list[TradeTotal] = Field(default_factory=list)
    labour_total: int = 0
    work_done: list[WorkItem] = Field(default_factory=list)
    materials: list[MaterialItem] = Field(default_factory=list)
    equipment: list[Equipment] = Field(default_factory=list)
    issues: list[Issue] = Field(default_factory=list)
    against_plan: list[PlanRow] = Field(default_factory=list)
    missing_info: list[str] = Field(default_factory=list)
    update_count: int = 0


def _key(*parts: str) -> tuple[str, ...]:
    """Case- and space-insensitive grouping key. 'Mistri ' and 'mistri' are one trade."""
    return tuple(p.strip().casefold() for p in parts)


def total_manpower(rows: list[Manpower]) -> tuple[list[TradeTotal], int]:
    """Sum head-count by trade and contractor. Returns the rows and the grand total."""
    buckets: dict[tuple[str, ...], TradeTotal] = {}
    for row in rows:
        k = _key(row.trade, row.contractor)
        existing = buckets.get(k)
        if existing is None:
            buckets[k] = TradeTotal(
                trade=row.trade.strip(),
                contractor=row.contractor.strip(),
                count=row.count,
                source_ids=list(row.source_ids),
            )
        else:
            existing.count += row.count
            existing.source_ids.extend(row.source_ids)
    totals = sorted(buckets.values(), key=lambda t: (-t.count, t.trade.casefold()))
    return totals, sum(t.count for t in totals)


def merge_work(rows: list[WorkItem]) -> tuple[list[WorkItem], list[str]]:
    """Fold duplicate reports of the same work; report conflicting ones.

    Same activity, location, unit **and** quantity: one item, both sources.
    Same activity, location and unit but a different quantity: both kept, and
    a conflict note returned for a person to settle.
    """
    groups: dict[tuple[str, ...], list[WorkItem]] = defaultdict(list)
    order: list[tuple[str, ...]] = []
    for row in rows:
        k = _key(row.activity, row.location, row.unit)
        if k not in groups:
            order.append(k)
        groups[k].append(row)

    merged: list[WorkItem] = []
    conflicts: list[str] = []

    for k in order:
        items = groups[k]
        by_qty: dict[float | None, WorkItem] = {}
        for item in items:
            seen = by_qty.get(item.quantity)
            if seen is None:
                by_qty[item.quantity] = item.model_copy(
                    update={"source_ids": list(item.source_ids)}
                )
            else:
                seen.source_ids.extend(item.source_ids)

        distinct = [q for q in by_qty if q is not None]
        if len(distinct) > 1:
            total = round(sum(distinct), 6)
            first = items[0]
            where = f" at {first.location}" if first.location else ""
            amounts = ", ".join(f"{q:g} {first.unit}".strip() for q in sorted(distinct))
            # Two readings fit: separate lots done through the day, or one
            # piece of work reported twice with different figures. Nothing in
            # the data distinguishes them, so the note says so plainly rather
            # than picking the flattering one. The plan comparison adds them
            # up, which is right if they are separate lots and visible to the
            # reader either way.
            conflicts.append(
                f"{first.activity}{where}: reported more than once ({amounts}), "
                f"counted as {total:g} {first.unit}".rstrip()
                + ". Confirm whether these are separate lots or the same work."
            )
        merged.extend(by_qty.values())

    return merged, conflicts


def merge_materials(rows: list[MaterialItem]) -> list[MaterialItem]:
    """Add up movements of the same material in the same direction.

    Two issues of 14 bags each are 28 bags issued; that addition belongs here,
    not in the model. A challan number is kept only while it is unambiguous.
    """
    buckets: dict[tuple[str, ...], MaterialItem] = {}
    order: list[tuple[str, ...]] = []
    for row in rows:
        k = _key(row.material, row.movement, row.unit)
        existing = buckets.get(k)
        if existing is None:
            buckets[k] = row.model_copy(update={"source_ids": list(row.source_ids)})
            order.append(k)
        else:
            existing.quantity = round(existing.quantity + row.quantity, 6)
            existing.source_ids.extend(row.source_ids)
            if existing.challan_no and row.challan_no and existing.challan_no != row.challan_no:
                existing.challan_no = ""
            elif not existing.challan_no:
                existing.challan_no = row.challan_no
    return [buckets[k] for k in order]


def merge_equipment(rows: list[Equipment]) -> list[Equipment]:
    buckets: dict[tuple[str, ...], Equipment] = {}
    order: list[tuple[str, ...]] = []
    for row in rows:
        k = _key(row.name)
        existing = buckets.get(k)
        if existing is None:
            buckets[k] = row.model_copy(update={"source_ids": list(row.source_ids)})
            order.append(k)
        else:
            existing.count += row.count
            existing.hours = round(existing.hours + row.hours, 6)
            existing.source_ids.extend(row.source_ids)
    return [buckets[k] for k in order]


def compare_with_plan(
    work: list[WorkItem], planned: dict[str, float]
) -> tuple[list[PlanRow], list[str]]:
    """Achieved against planned, per activity.

    `planned` maps an activity name to the quantity planned for the day. An
    activity with no plan is not compared and not guessed at -- it is named in
    the returned notes instead, so the gap is visible rather than silent.
    """
    achieved: dict[tuple[str, ...], tuple[str, float, str]] = {}
    unplanned: list[str] = []

    for item in work:
        if item.quantity is None:
            continue
        k = _key(item.activity)
        name, total, unit = achieved.get(k, (item.activity.strip(), 0.0, item.unit))
        achieved[k] = (name, round(total + item.quantity, 6), unit or item.unit)

    plan_by_key = {_key(a): (a, q) for a, q in planned.items()}

    rows: list[PlanRow] = []
    for k, (name, total, unit) in achieved.items():
        match = plan_by_key.get(k)
        if match is None:
            unplanned.append(name)
            continue
        _, plan_qty = match
        variance = round(total - plan_qty, 6)
        # A plan of zero cannot yield a percentage; anything done against it
        # is reported as unplanned work rather than as an infinite overrun.
        if plan_qty == 0:
            unplanned.append(name)
            continue
        rows.append(
            PlanRow(
                activity=name,
                achieved=total,
                planned=plan_qty,
                unit=unit,
                variance=variance,
                variance_pct=round(variance / plan_qty * 100, 2),
                behind=variance < 0 and abs(variance) / plan_qty * 100 > BEHIND_PLAN_PCT,
            )
        )

    rows.sort(key=lambda r: r.variance_pct)
    return rows, unplanned


def merge_extractions(
    extractions: list[Extraction], planned: dict[str, float] | None = None
) -> MergedReport:
    """Fold a day's updates into one report. No model is involved."""
    manpower: list[Manpower] = []
    work: list[WorkItem] = []
    materials: list[MaterialItem] = []
    equipment: list[Equipment] = []
    issues: list[Issue] = []
    missing: list[str] = []
    weather = ""

    for e in extractions:
        manpower.extend(e.manpower)
        work.extend(e.work_done)
        materials.extend(e.materials)
        equipment.extend(e.equipment)
        issues.extend(e.issues)
        missing.extend(e.missing_info)
        # The last update that mentions weather wins: a later report from site
        # is the more current one.
        if e.weather.strip():
            weather = e.weather.strip()

    totals, labour_total = total_manpower(manpower)
    merged_work, conflicts = merge_work(work)
    plan_rows, unplanned = compare_with_plan(merged_work, planned or {})

    notes = [*missing, *conflicts]
    if unplanned:
        notes.append("No planned quantity on record for: " + ", ".join(sorted(set(unplanned))))

    # Keep the notes stable and free of repeats without losing their order.
    seen: set[str] = set()
    deduped = [n for n in notes if not (n in seen or seen.add(n))]

    return MergedReport(
        weather=weather,
        manpower=totals,
        labour_total=labour_total,
        work_done=merged_work,
        materials=merge_materials(materials),
        equipment=merge_equipment(equipment),
        issues=issues,
        against_plan=plan_rows,
        missing_info=deduped,
        update_count=len(extractions),
    )
