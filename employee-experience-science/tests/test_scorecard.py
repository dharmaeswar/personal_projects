"""Tests for the workforce scorecard (targets, RAG, quarterly cohorts)."""

from experience_science.data import generate
from experience_science.scorecard import (
    build_scorecard,
    compute_metrics,
    quarterly_cohorts,
    rag_status,
    summarize,
)


def _row(attrition=0, exp=4.0, wb=4.0, overtime=5.0, changes=1):
    return {
        "org": "Tech",
        "attrition": attrition,
        "experience_score": exp,
        "wellbeing_score": wb,
        "overtime_hours_week": overtime,
        "schedule_changes_month": changes,
    }


def test_compute_metrics_hand_computed():
    rows = [
        _row(attrition=1, exp=3.0, wb=2.0, overtime=12.0, changes=5),
        _row(attrition=0, exp=5.0, wb=4.0, overtime=8.0, changes=0),
        _row(attrition=0, exp=4.0, wb=3.0, overtime=11.0, changes=4),
        _row(attrition=0, exp=4.0, wb=3.0, overtime=9.0, changes=2),
    ]
    m = compute_metrics(rows)
    assert m["attrition_rate"] == 0.25
    assert m["mean_experience"] == 4.0
    assert m["mean_wellbeing"] == 3.0
    assert m["overtime_over_10_share"] == 0.5
    assert m["unstable_schedule_share"] == 0.5


def test_compute_metrics_empty_raises():
    try:
        compute_metrics([])
    except ValueError:
        return
    raise AssertionError("expected ValueError on empty rows")


def test_rag_green_on_target():
    assert rag_status("attrition_rate", 0.08) == "Green"
    assert rag_status("attrition_rate", 0.05) == "Green"
    assert rag_status("mean_experience", 3.60) == "Green"
    assert rag_status("mean_experience", 4.10) == "Green"


def test_rag_amber_within_ten_percent():
    # Lower-is-better: 8.0% target, 8.5% is within 10% -> Amber.
    assert rag_status("attrition_rate", 0.085) == "Amber"
    # Higher-is-better: 3.60 target, 3.40 is within 10% -> Amber.
    assert rag_status("mean_experience", 3.40) == "Amber"


def test_rag_red_beyond_ten_percent():
    assert rag_status("attrition_rate", 0.12) == "Red"
    assert rag_status("mean_experience", 3.00) == "Red"
    assert rag_status("overtime_over_10_share", 0.30) == "Red"


def test_quarterly_cohorts_deterministic_and_cover_all():
    rows = generate()
    first = quarterly_cohorts(rows)
    second = quarterly_cohorts(rows)
    assert first.keys() == {"Q1", "Q2", "Q3", "Q4"}
    assert sum(len(c) for c in first.values()) == 1200
    assert [r["employee_id"] for r in first["Q1"]] == [
        r["employee_id"] for r in second["Q1"]
    ]
    ids = [r["employee_id"] for c in first.values() for r in c]
    assert len(set(ids)) == 1200


def test_build_scorecard_on_real_data():
    rows = generate()
    sc = build_scorecard(rows)
    assert sc["n"] == 1200
    assert set(sc["metrics"]) == {
        "attrition_rate",
        "mean_experience",
        "mean_wellbeing",
        "overtime_over_10_share",
        "unstable_schedule_share",
    }
    for name, m in sc["metrics"].items():
        assert m["rag"] in ("Green", "Amber", "Red")
        assert set(m["quarterly"]) == {"Q1", "Q2", "Q3", "Q4"}
    # Annual attrition on the synthetic data is ~11.5%: above the 8%
    # target by more than 10%, so it must read Red, not Green.
    assert sc["metrics"]["attrition_rate"]["rag"] == "Red"
    assert sc["metrics"]["attrition_rate"]["annual"] > 0.08
    # Experience and wellbeing means sit near 3.6-3.7; neither is Red
    # by a wide margin, and the by-org table covers all five orgs.
    assert set(sc["by_org"]) == {
        "Fulfillment",
        "Sortation",
        "Delivery",
        "Corporate",
        "Tech",
    }


def test_summarize_names_red_metrics():
    rows = generate()
    lines = summarize(build_scorecard(rows))
    text = "\n".join(lines)
    assert "Annual review:" in text
    assert "Attrition rate" in text
    assert "QUARTERLY INTERPRETATION" in text
    assert "Red metrics to act on first" in text
