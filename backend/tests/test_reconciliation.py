"""Reconciliation over recorded data. Every expected figure is worked by hand."""

from datetime import date

import pytest

from app.tools.reconciliation import (
    MovementRecord,
    Norm,
    WorkRecord,
    convert,
    normalize_unit,
    reconcile_period,
    resolve_norms,
    stock_on_hand,
)

D1, D2, D3 = date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3)

RCC = [
    Norm(
        activity="RCC M25",
        aliases=["slab casting"],
        material="Cement",
        qty_per_unit=8,
        unit="bag",
        work_unit="m3",
    ),
    Norm(activity="RCC M25", material="Sand", qty_per_unit=0.42, unit="m3", work_unit="m3"),
]


def _line(result, material):
    return next(line for line in result.lines if line.material.lower() == material.lower())


def test_units_are_normalised_and_mass_converts_exactly():
    assert normalize_unit("Cum") == "m3"
    assert normalize_unit("m³") == "m3"
    assert normalize_unit(" Bags ") == "bag"
    assert convert(2.5, "MT", "kg") == 2500
    assert convert(3, "quintal", "MT") == pytest.approx(0.3)
    # Bags are never turned into kilograms.
    assert convert(10, "bag", "kg") is None
    assert convert(10, "", "bag") is None


def test_issued_basis_flags_excess():
    # Work: 20 + 30 = 50 m3 of RCC (one reported under its alias).
    # Theoretical cement 50 x 8 = 400 bags; sand 50 x 0.42 = 21 m3.
    # Issued cement 250 + 190 - 10 returned = 430 -> +30 bags, +7.5 % -> excess.
    # Issued sand 21 -> 0 % -> ok.
    result = reconcile_period(
        period_from=D1,
        period_to=D2,
        work=[
            WorkRecord(activity="RCC M25", quantity=20, unit="cum", on_date=D1),
            WorkRecord(activity="Slab Casting", quantity=30, unit="m3", on_date=D2),
        ],
        movements=[
            MovementRecord(
                movement="issued", material="cement", quantity=250, unit="bags", on_date=D1
            ),
            MovementRecord(
                movement="issued", material="Cement", quantity=190, unit="bag", on_date=D2
            ),
            MovementRecord(
                movement="returned", material="cement", quantity=10, unit="bag", on_date=D2
            ),
            MovementRecord(movement="issued", material="sand", quantity=21, unit="cum", on_date=D2),
        ],
        norms=RCC,
    )
    cement = _line(result, "cement")
    assert cement.theoretical == 400
    assert cement.actual == 430
    assert cement.basis == "issued"
    assert cement.variance == 30
    assert cement.variance_pct == 7.5
    assert cement.status == "excess"
    sand = _line(result, "sand")
    assert sand.theoretical == 21
    assert sand.status == "ok"
    assert result.flagged == 1


def test_stock_counts_win_over_issues_when_both_ends_are_counted():
    # Opening (count on 30 Nov) 100, received 400, closing (count on 3 Dec) 120:
    # actual = 100 + 400 - 120 = 380. Theoretical 50 x 8 = 400.
    # Variance -20 = -5 % -> shortfall.
    result = reconcile_period(
        period_from=D1,
        period_to=D3,
        work=[WorkRecord(activity="RCC M25", quantity=50, unit="m3", on_date=D2)],
        movements=[
            MovementRecord(
                movement="stock_count",
                material="Cement",
                quantity=90,
                unit="bag",
                on_date=date(2026, 11, 20),
            ),
            MovementRecord(
                movement="stock_count",
                material="Cement",
                quantity=100,
                unit="bag",
                on_date=date(2026, 11, 30),
            ),
            MovementRecord(
                movement="received", material="Cement", quantity=400, unit="bag", on_date=D1
            ),
            MovementRecord(
                movement="issued", material="Cement", quantity=999, unit="bag", on_date=D2
            ),
            MovementRecord(
                movement="stock_count", material="Cement", quantity=120, unit="bag", on_date=D3
            ),
        ],
        norms=RCC[:1],
    )
    cement = _line(result, "cement")
    assert (cement.opening, cement.received, cement.closing) == (100, 400, 120)
    assert cement.actual == 380
    assert cement.basis == "stock_count"
    assert cement.variance_pct == -5.0
    assert cement.status == "shortfall"


def test_gaps_are_named_not_filled():
    result = reconcile_period(
        period_from=D1,
        period_to=D1,
        work=[
            WorkRecord(activity="RCC M25", quantity=10, unit="m3", on_date=D1),
            WorkRecord(activity="Plastering", quantity=200, unit="sqm", on_date=D1),
            WorkRecord(activity="RCC M25", quantity=5, unit="m2", on_date=D1),
        ],
        movements=[
            # Steel issued with no norm covering it.
            MovementRecord(
                movement="issued", material="Steel", quantity=1.2, unit="MT", on_date=D1
            ),
            # A unit-less issue cannot be counted as bags.
            MovementRecord(movement="issued", material="Cement", quantity=28, unit="", on_date=D1),
            # A delivery alone is not consumption.
            MovementRecord(
                movement="received", material="Bricks", quantity=5000, unit="nos", on_date=D1
            ),
        ],
        norms=RCC[:1],
    )
    reasons = {(u.activity, u.unit): u.reason for u in result.unmatched_work}
    assert "No consumption norm" in reasons[("Plastering", "sqm")]
    assert "per m3" in reasons[("RCC M25", "m2")]
    assert _line(result, "steel").status == "no_norm"
    cement = _line(result, "cement")
    assert cement.theoretical == 80  # 10 m3 x 8
    assert cement.status == "no_actual"  # not "100 % saving"
    assert any("Cement issued of 28" in n for n in result.notes)
    assert not any(line.material == "Bricks" for line in result.lines)
    assert result.flagged == 0


def test_project_norm_replaces_company_default():
    company = Norm(activity="RCC M25", material="Cement", qty_per_unit=8, unit="bag")
    project = Norm(
        activity="rcc m25", material="cement", qty_per_unit=7.5, unit="bag", project_specific=True
    )
    assert [n.qty_per_unit for n in resolve_norms([company, project])] == [7.5]
    assert [n.qty_per_unit for n in resolve_norms([project, company])] == [7.5]


def test_mass_norms_and_issues_convert():
    # 4 m3 at 80 kg/m3 = 320 kg; issued 0.33 MT = 330 kg -> +10 kg = +3.125 % -> excess.
    result = reconcile_period(
        period_from=D1,
        period_to=D1,
        work=[WorkRecord(activity="Footing", quantity=4, unit="m3", on_date=D1)],
        movements=[
            MovementRecord(
                movement="issued", material="Steel", quantity=0.33, unit="MT", on_date=D1
            )
        ],
        norms=[
            Norm(activity="Footing", material="Steel", qty_per_unit=80, unit="kg", work_unit="m3")
        ],
    )
    steel = _line(result, "steel")
    assert steel.actual == 330
    assert steel.variance_pct == 3.12
    assert steel.status == "excess"


def test_stock_on_hand_from_last_count():
    # Count 100 at end of 1 Dec; on 2 Dec +50 received, -30 issued -> 120.
    # The issue of 40 on 1 Dec happened before that day's count, so it is not
    # subtracted again.
    stock = stock_on_hand(
        [
            MovementRecord(
                movement="received", material="Cement", quantity=200, unit="bag", on_date=D1
            ),
            MovementRecord(
                movement="issued", material="Cement", quantity=40, unit="bag", on_date=D1
            ),
            MovementRecord(
                movement="stock_count", material="Cement", quantity=100, unit="bag", on_date=D1
            ),
            MovementRecord(
                movement="received", material="cement", quantity=50, unit="bags", on_date=D2
            ),
            MovementRecord(
                movement="issued", material="Cement", quantity=30, unit="bag", on_date=D2
            ),
            MovementRecord(
                movement="issued", material="Cement", quantity=1, unit="bag", on_date=D3
            ),
        ],
        as_of=D2,
    )
    assert stock["cement"]["balance"] == 120
    assert stock["cement"]["last_count_date"] == D1


def test_backwards_period_is_refused():
    with pytest.raises(ValueError):
        reconcile_period(period_from=D2, period_to=D1, work=[], movements=[], norms=[])


def test_an_excess_next_to_uncounted_work_is_qualified():
    """10 m3 counted (80 bags needed), 5 m3 unmatched; 120 bags issued -> +50 %, with a warning."""
    result = reconcile_period(
        period_from=D1,
        period_to=D1,
        work=[
            WorkRecord(activity="RCC M25", quantity=10, unit="m3", on_date=D1),
            WorkRecord(activity="Column casting L7", quantity=5, unit="m3", on_date=D1),
        ],
        movements=[
            MovementRecord(
                movement="issued", material="Cement", quantity=120, unit="bag", on_date=D1
            )
        ],
        norms=RCC[:1],
    )
    assert _line(result, "cement").variance_pct == 50.0
    assert result.notes[0].startswith("1 work item(s) could not be counted")
