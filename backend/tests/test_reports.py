"""Hand-checked arithmetic for the daily report.

Every expected number here was worked out on paper first. If one of these
fails, the maths changed -- not the test.
"""

from __future__ import annotations

import pytest

from app.tools.reports import (
    BEHIND_PLAN_PCT,
    Equipment,
    Extraction,
    Manpower,
    MaterialItem,
    WorkItem,
    compare_with_plan,
    merge_extractions,
    merge_materials,
    merge_work,
    total_manpower,
)


def test_manpower_totals_by_trade_and_contractor():
    rows = [
        Manpower(trade="Mason", contractor="Shah Labour", count=18, source_ids=["u1"]),
        Manpower(trade="Helper", contractor="Shah Labour", count=25, source_ids=["u1"]),
        Manpower(trade="Mason", contractor="Shah Labour", count=4, source_ids=["u2"]),
        Manpower(trade="Mason", contractor="Patel Gang", count=6, source_ids=["u3"]),
    ]
    totals, grand = total_manpower(rows)
    # 18 + 4 = 22 Shah masons, 6 Patel masons, 25 helpers. 22 + 6 + 25 = 53.
    assert grand == 53
    by = {(t.trade, t.contractor): t for t in totals}
    assert by[("Mason", "Shah Labour")].count == 22
    assert by[("Mason", "Shah Labour")].source_ids == ["u1", "u2"]
    assert by[("Mason", "Patel Gang")].count == 6
    assert by[("Helper", "Shah Labour")].count == 25


def test_trade_names_merge_regardless_of_case_and_spacing():
    rows = [
        Manpower(trade="Mason", count=10, source_ids=["u1"]),
        Manpower(trade=" mason ", count=5, source_ids=["u2"]),
    ]
    totals, grand = total_manpower(rows)
    assert len(totals) == 1
    assert grand == 15


def test_two_supervisors_reporting_the_same_work_make_one_item():
    rows = [
        WorkItem(
            activity="RCC M25 slab",
            location="Block B, 3rd floor",
            quantity=42,
            unit="m3",
            source_ids=["u1"],
        ),
        WorkItem(
            activity="RCC M25 slab",
            location="Block B, 3rd floor",
            quantity=42,
            unit="m3",
            source_ids=["u2"],
        ),
    ]
    merged, conflicts = merge_work(rows)
    assert len(merged) == 1
    assert merged[0].quantity == 42
    assert merged[0].source_ids == ["u1", "u2"]
    assert conflicts == []


def test_conflicting_quantities_are_kept_apart_and_flagged():
    """The one case where the code must refuse to decide."""
    rows = [
        WorkItem(activity="Plaster", location="L4", quantity=310, unit="m2", source_ids=["u1"]),
        WorkItem(activity="Plaster", location="L4", quantity=280, unit="m2", source_ids=["u2"]),
    ]
    merged, conflicts = merge_work(rows)
    # Neither collapsed to one figure nor averaged: both survive on the report,
    # and the note names the sum it would be if they are separate lots.
    assert sorted(m.quantity for m in merged) == [280, 310]
    assert len(conflicts) == 1
    assert "280 m2, 310 m2" in conflicts[0]
    assert "counted as 590 m2" in conflicts[0]
    assert "separate lots or the same work" in conflicts[0]


def test_work_without_a_quantity_is_kept_but_invents_nothing():
    rows = [WorkItem(activity="Plastering", source_ids=["u1"])]
    merged, conflicts = merge_work(rows)
    assert merged[0].quantity is None
    assert conflicts == []


def test_materials_in_the_same_direction_are_added():
    rows = [
        MaterialItem(
            material="Cement", movement="issued", quantity=14, unit="bags", source_ids=["u1"]
        ),
        MaterialItem(
            material="Cement", movement="issued", quantity=14, unit="bags", source_ids=["u2"]
        ),
        MaterialItem(
            material="Cement", movement="received", quantity=100, unit="bags", source_ids=["u3"]
        ),
    ]
    merged = merge_materials(rows)
    issued = next(m for m in merged if m.movement == "issued")
    received = next(m for m in merged if m.movement == "received")
    assert issued.quantity == 28
    assert issued.source_ids == ["u1", "u2"]
    # Receiving is not netted off against issuing; they are different facts.
    assert received.quantity == 100


def test_a_contradicted_challan_number_is_dropped_rather_than_guessed():
    rows = [
        MaterialItem(
            material="Sand", movement="received", quantity=10, unit="m3", challan_no="A-1"
        ),
        MaterialItem(
            material="Sand", movement="received", quantity=10, unit="m3", challan_no="B-2"
        ),
    ]
    merged = merge_materials(rows)
    assert merged[0].quantity == 20
    assert merged[0].challan_no == ""


def test_plan_comparison_percentages():
    work = [
        WorkItem(activity="RCC", quantity=142, unit="m3"),
        WorkItem(activity="Plaster", quantity=310, unit="m2"),
        WorkItem(activity="Brickwork", quantity=18, unit="m3"),
    ]
    rows, unplanned = compare_with_plan(work, {"RCC": 150.0, "Plaster": 280.0, "Brickwork": 24.0})
    by = {r.activity: r for r in rows}

    # 142 - 150 = -8; -8 / 150 = -5.33%; 5.33 < 20 so not behind.
    assert by["RCC"].variance == -8
    assert by["RCC"].variance_pct == pytest.approx(-5.33)
    assert by["RCC"].behind is False

    # 310 - 280 = +30; +30 / 280 = +10.71%; ahead of plan.
    assert by["Plaster"].variance == 30
    assert by["Plaster"].variance_pct == pytest.approx(10.71)
    assert by["Plaster"].behind is False

    # 18 - 24 = -6; -6 / 24 = -25%; 25 > 20 so behind.
    assert by["Brickwork"].variance == -6
    assert by["Brickwork"].variance_pct == pytest.approx(-25.0)
    assert by["Brickwork"].behind is True

    assert unplanned == []


def test_exactly_twenty_percent_behind_is_not_yet_behind():
    """The threshold is a boundary, so it gets its own test."""
    work = [WorkItem(activity="Shuttering", quantity=80, unit="m2")]
    rows, _ = compare_with_plan(work, {"Shuttering": 100.0})
    assert rows[0].variance_pct == -20.0
    assert BEHIND_PLAN_PCT == 20.0
    assert rows[0].behind is False


def test_an_activity_with_no_plan_is_named_not_assumed():
    work = [WorkItem(activity="Site clearance", quantity=5, unit="m3")]
    rows, unplanned = compare_with_plan(work, {"RCC": 150.0})
    assert rows == []
    assert unplanned == ["Site clearance"]


def test_the_same_activity_in_two_places_is_summed_for_the_plan():
    work = [
        WorkItem(activity="RCC", location="Block A", quantity=60, unit="m3"),
        WorkItem(activity="RCC", location="Block B", quantity=82, unit="m3"),
    ]
    rows, _ = compare_with_plan(work, {"RCC": 150.0})
    # 60 + 82 = 142 against 150.
    assert rows[0].achieved == 142
    assert rows[0].variance == -8


def test_full_merge_of_a_days_updates():
    """The blueprint's worked example, end to end."""
    day = [
        Extraction(
            manpower=[Manpower(trade="Mason", count=18, source_ids=["u1"])],
            work_done=[
                WorkItem(
                    activity="RCC M25 slab",
                    location="Block B, 3rd floor",
                    quantity=42,
                    unit="m3",
                    source_ids=["u1"],
                )
            ],
            weather="Clear",
        ),
        Extraction(
            manpower=[Manpower(trade="Helper", count=25, source_ids=["u2"])],
            work_done=[
                WorkItem(
                    activity="RCC M25 slab",
                    location="Block B, 3rd floor",
                    quantity=42,
                    unit="m3",
                    source_ids=["u2"],
                )
            ],
            materials=[
                MaterialItem(
                    material="Cement",
                    movement="issued",
                    quantity=28,
                    unit="bags",
                    source_ids=["u2"],
                )
            ],
            equipment=[Equipment(name="Concrete pump", hours=6, source_ids=["u2"])],
            missing_info=["No weather recorded after 4 pm"],
            weather="Light rain in the evening",
        ),
    ]
    report = merge_extractions(day, planned={"RCC M25 slab": 50.0})

    assert report.update_count == 2
    assert report.labour_total == 43  # 18 + 25
    # Both supervisors reported the same pour: one item, two sources.
    assert len(report.work_done) == 1
    assert report.work_done[0].source_ids == ["u1", "u2"]
    # 42 against 50 is -8, which is -16% -- short, but not past the 20% mark.
    assert report.against_plan[0].variance_pct == pytest.approx(-16.0)
    assert report.against_plan[0].behind is False
    # The later update's weather wins.
    assert report.weather == "Light rain in the evening"
    assert "No weather recorded after 4 pm" in report.missing_info
    assert report.materials[0].quantity == 28
    assert report.equipment[0].hours == 6


def test_an_empty_day_produces_an_empty_report_not_an_error():
    report = merge_extractions([])
    assert report.labour_total == 0
    assert report.work_done == []
    assert report.update_count == 0
