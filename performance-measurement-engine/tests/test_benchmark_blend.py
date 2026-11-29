"""Golden-value regression tests for benchmark blending, drift and reconciliation diagnostics."""

import pytest

from perf.benchmark_blend import (
    blend_return, check_blend_definition, drift_report, reconcile_values,
    diagnose_deviation, data_quality_checks,
)


def test_blend_return_hand_computed():
    # 60% equity at 10% + 40% bonds at 4% = 7.6%.
    assert blend_return({"equity": 0.6, "bond": 0.4},
                        {"equity": 0.10, "bond": 0.04}) == pytest.approx(0.076)


def test_blend_return_rejects_weights_not_summing_to_one():
    with pytest.raises(ValueError):
        blend_return({"equity": 0.6, "bond": 0.39},
                     {"equity": 0.10, "bond": 0.04})


def test_blend_return_rejects_mismatched_sleeves():
    with pytest.raises(ValueError):
        blend_return({"equity": 0.6, "bond": 0.4},
                     {"equity": 0.10, "cash": 0.02})


def test_blend_return_rejects_negative_weight():
    with pytest.raises(ValueError):
        blend_return({"equity": 1.1, "bond": -0.1},
                     {"equity": 0.10, "bond": 0.04})


def test_check_blend_definition_flags_bad_sum():
    issues = check_blend_definition({"equity": 0.6, "bond": 0.39})
    assert len(issues) == 1
    assert "0.990000" in issues[0]


def test_check_blend_definition_clean():
    assert check_blend_definition({"equity": 0.6, "bond": 0.4}) == []


def test_check_blend_definition_flags_negative_weight():
    issues = check_blend_definition({"equity": 1.1, "bond": -0.1})
    assert any("negative weight" in i for i in issues)
    assert any("above 1" in i for i in issues)


def test_drift_report_flags_drifted_sleeves():
    rows = drift_report({"equity": 0.6, "bond": 0.4},
                        {"equity": 0.65, "bond": 0.35}, threshold=0.03)
    by_sleeve = {r["sleeve"]: r for r in rows}
    assert by_sleeve["equity"]["drift"] == pytest.approx(0.05)
    assert by_sleeve["bond"]["drift"] == pytest.approx(-0.05)
    assert all(r["flagged"] for r in rows)


def test_drift_report_quiet_within_threshold():
    rows = drift_report({"equity": 0.6, "bond": 0.4},
                        {"equity": 0.62, "bond": 0.38}, threshold=0.03)
    assert not any(r["flagged"] for r in rows)


def test_drift_report_rejects_mismatched_sleeves():
    with pytest.raises(ValueError):
        drift_report({"equity": 0.6}, {"equity": 0.6, "bond": 0.4})


def test_reconcile_values_statuses():
    rows = reconcile_values({"A": 1_000_000, "B": 500_000, "C": 950_000},
                            {"A": 999_000, "B": 500_000, "C": 1_000_000},
                            tolerance_bps=5.0)
    by_account = {r["account"]: r for r in rows}
    # A: break 1,000 = 10.01 bps -> review.
    assert by_account["A"]["break"] == 1000
    assert by_account["A"]["bps"] == pytest.approx(10.01, rel=1e-3)
    assert by_account["A"]["status"] == "review"
    # B: exact match -> ok.
    assert by_account["B"]["break"] == 0
    assert by_account["B"]["bps"] == 0.0
    assert by_account["B"]["status"] == "ok"
    # C: break -50,000 = -500 bps -> break.
    assert by_account["C"]["break"] == -50000
    assert by_account["C"]["bps"] == pytest.approx(-500.0)
    assert by_account["C"]["status"] == "break"


def test_reconcile_values_rejects_mismatched_accounts():
    with pytest.raises(ValueError):
        reconcile_values({"A": 100}, {"A": 100, "B": 200})


def test_reconcile_values_rejects_zero_custodian():
    with pytest.raises(ValueError):
        reconcile_values({"A": 100}, {"A": 0})


def test_diagnose_deviation_decomposes_and_names_largest():
    result = diagnose_deviation(0.076, 0.081, definition_part=0.001, drift_part=0.003)
    assert result["deviation"] == pytest.approx(0.005)
    assert result["parts"]["residual"] == pytest.approx(0.001)
    assert result["largest_contributor"] == "allocation_drift"
    assert "50.00 bps" in result["finding"]
    assert "allocation drift" in result["finding"]


def test_diagnose_deviation_exact_match_is_zero():
    result = diagnose_deviation(0.076, 0.076, definition_part=0.0, drift_part=0.0)
    assert result["deviation"] == 0.0
    assert result["parts"]["residual"] == 0.0


def test_data_quality_checks_find_all_four_issue_kinds():
    records = [
        {"account": "A", "date": "2026-11-27", "market_value": 1000.0, "return": 0.01},
        {"account": "B", "date": "2026-11-27", "market_value": None, "return": 0.02},
        {"account": "C", "date": "2026-11-27", "market_value": -50.0, "return": None},
        {"account": "A", "date": "2026-11-27", "market_value": 1000.0, "return": 0.01},
    ]
    issues = data_quality_checks(records)
    kinds = sorted(i["check"] for i in issues)
    assert kinds == ["duplicate", "missing_return", "missing_value", "negative_value"]


def test_data_quality_checks_clean_records():
    records = [{"account": "A", "date": "2026-11-27",
                "market_value": 1000.0, "return": 0.01}]
    assert data_quality_checks(records) == []
