from master_data.seed import build_db
from master_data.sourcing_core import (
    lead_time_outliers,
    single_source_items,
    sourcing_coverage,
    sourcing_health_summary,
    supplier_scorecard,
    unsourced_active_items,
)


def test_unsourced_active_items():
    # SRC-04 names no supplier; ITM-1015/1009/1010/1013 have no sourcing row.
    assert unsourced_active_items(build_db()) == [
        "ITM-1004", "ITM-1006", "ITM-1007", "ITM-1008", "ITM-1009",
        "ITM-1010", "ITM-1013", "ITM-1015"]


def test_coverage_counts():
    cov = sourcing_coverage(build_db())
    assert cov["active_items"] == 12
    assert cov["sourced_items"] == 4
    assert cov["coverage_pct"] == 33.3


def test_single_source_items():
    items = single_source_items(build_db())
    assert "ITM-1001" in items and "ITM-1004" not in items


def test_lead_time_outliers_catch_negative():
    out = lead_time_outliers(build_db())
    assert [(o["sourcing_id"], o["lead_time_days"]) for o in out] == [
        ("SRC-05", -5)]


def test_lead_time_outliers_respect_threshold():
    out = lead_time_outliers(build_db(), max_days=20)
    assert {o["sourcing_id"] for o in out} == {"SRC-01", "SRC-03", "SRC-05"}


def test_supplier_scorecard_excludes_bad_rows():
    card = supplier_scorecard(build_db())
    ids = [c["supplier_id"] for c in card]
    assert "SUP-505" not in ids  # negative lead time excluded
    assert card[0]["active_items"] == 1


def test_scorecard_average_lead_time():
    card = {c["supplier_id"]: c for c in supplier_scorecard(build_db())}
    assert card["SUP-501"]["avg_lead_time_days"] == 21.0


def test_health_summary_shape():
    summary = sourcing_health_summary(build_db())
    assert summary["coverage_pct"] == 33.3
    assert summary["suppliers"] == 4
    assert len(summary["lead_time_outliers"]) == 1
