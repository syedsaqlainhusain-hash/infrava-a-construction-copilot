import pytest

from app.tools.materials import (
    MaterialStock,
    UnknownActivityError,
    WorkDone,
    reconcile,
    theoretical_consumption,
)

NORMS = {
    "RCC_M25_m3": {"cement_bags": 8.0, "sand_m3": 0.42},
    "PLASTER_12MM_m2": {"cement_bags": 0.1},
}


def test_theoretical_sums_across_activities():
    work = [
        WorkDone(activity="RCC_M25_m3", quantity=50),
        WorkDone(activity="PLASTER_12MM_m2", quantity=200),
    ]
    # cement: 50*8 + 200*0.1 = 420 ; sand: 50*0.42 = 21
    assert theoretical_consumption(work, NORMS) == {"cement_bags": 420.0, "sand_m3": 21.0}


def test_excess_flagged_from_stock_counts():
    work = [WorkDone(activity="RCC_M25_m3", quantity=50)]  # theoretical cement 400
    stock = [
        MaterialStock(material="cement_bags", opening=100, received=400, closing=60)
    ]  # actual 440
    (row,) = reconcile(work, stock, NORMS, tolerance_pct=3)
    assert row.actual == 440
    assert row.variance == 40
    assert row.variance_pct == 10.0
    assert row.status == "excess"


def test_within_tolerance_is_ok_using_issued():
    work = [WorkDone(activity="RCC_M25_m3", quantity=50)]  # theoretical sand 21
    stock = [MaterialStock(material="sand_m3", issued=21.5)]  # +2.38%
    (row,) = reconcile(work, stock, NORMS, tolerance_pct=3)
    assert row.status == "ok"


def test_shortfall_and_no_norm():
    work = [WorkDone(activity="RCC_M25_m3", quantity=10)]  # cement 80
    stock = [
        MaterialStock(material="cement_bags", issued=70),
        MaterialStock(material="bricks_nos", issued=500),
    ]
    rows = {r.material: r for r in reconcile(work, stock, NORMS)}
    assert rows["cement_bags"].status == "shortfall"
    assert rows["bricks_nos"].status == "no_norm"


def test_unknown_activity_raises():
    with pytest.raises(UnknownActivityError):
        theoretical_consumption([WorkDone(activity="NOPE", quantity=1)], NORMS)


def test_missing_stock_data_raises():
    with pytest.raises(ValueError):
        MaterialStock(material="cement_bags", received=10).actual_consumption()
