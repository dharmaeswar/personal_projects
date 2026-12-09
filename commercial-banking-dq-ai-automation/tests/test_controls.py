"""Tests for the control framework, quarantine and DQ score."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cb_dq_ai import controls, data


def _results():
    return controls.run_controls(data.build_db())


def test_eleven_controls_run():
    assert len(_results()) == 11


def test_three_controls_pass_eight_fail():
    results = _results()
    passed = [r.check_id for r in results if r.passed]
    failed = [r.check_id for r in results if not r.passed]
    assert passed == ["DQ-02", "DQ-10", "DQ-11"]
    assert failed == ["DQ-01", "DQ-03", "DQ-04", "DQ-05",
                      "DQ-06", "DQ-07", "DQ-08", "DQ-09"]


def test_dq_score_is_3_of_11():
    results = _results()
    assert controls.dq_score(results) == 3 / 11


def test_failure_rate_uses_table_total():
    results = _results()
    by_id = {r.check_id: r for r in results}
    # DQ-01: 1 of 10 borrowers missing a rating.
    assert by_id["DQ-01"].failure_rate == 0.1
    # DQ-03: 1 duplicate group over 15 loan rows.
    assert by_id["DQ-03"].failure_rate == 1 / 15


def test_quarantine_lists_only_failures():
    quarantined = controls.quarantine(_results())
    assert set(quarantined) == {"DQ-01", "DQ-03", "DQ-04", "DQ-05",
                                "DQ-06", "DQ-07", "DQ-08", "DQ-09"}
    assert quarantined["DQ-04"][0]["loan_id"] == "L2011"


def test_failing_by_severity_counts_rows():
    counts = controls.failing_by_severity(_results())
    # 3 critical rows (DQ-03, DQ-04, DQ-07), 3 high (DQ-01, DQ-05, DQ-08),
    # 2 medium (DQ-06, DQ-09), 0 low.
    assert counts == {"critical": 3, "high": 3, "medium": 2, "low": 0}


def test_control_result_dict_shape():
    result = [r for r in _results() if r.check_id == "DQ-04"][0]
    d = result.to_dict()
    assert d["asset"] == "loans.outstanding_amt"
    assert d["owner"] == "Loan Operations Steward"
    assert d["severity"] == "critical"
    assert d["category"] == "validity"
    assert d["passed"] is False
    assert d["offending_rows"] == 1
