"""Tests for metadata catalog, lineage and the governance dashboard."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cb_dq_ai import agent, controls, dashboard, data, lineage, profiling


def _run():
    conn = data.build_db()
    results = controls.run_controls(conn)
    triaged = agent.triage_all(results)
    _, _, diff = profiling.reconcile_segment_outstanding(conn)
    return dashboard.build_metrics(results, triaged, diff)


def test_definition_known_field():
    text = lineage.definition("loans.outstanding_amt")
    assert text is not None and "outstanding balance" in text


def test_definition_unknown_field_is_none():
    assert lineage.definition("loans.no_such_field") is None


def test_lineage_traces_to_source():
    assert "servicing.loan_balances" in lineage.lineage("loans.outstanding_amt")
    assert lineage.lineage("no.such.field") == []


def test_catalog_has_seven_governed_fields():
    assert len(lineage.catalog_table()) == 7


def test_governance_coverage_is_six_of_seven():
    # loans.commitment_amt is catalogued but has no dedicated control; it is
    # only checked as the comparison side of DQ-05. The gap is honest.
    results = controls.run_controls(data.build_db())
    cov = lineage.coverage(results)
    assert cov["governed_fields"] == 7
    assert cov["fields_with_controls"] == 6
    assert cov["coverage"] == round(6 / 7, 2)


def test_dashboard_metrics():
    m = _run()
    assert m["controls_run"] == 11
    assert m["controls_passed"] == 3
    assert m["controls_failed"] == 8
    assert m["dq_score"] == round(3 / 11, 3)
    assert m["issues_triaged"] == 8
    assert m["auto_approved_actions"] == 3
    assert m["human_approval_required"] == 5
    assert m["reconciliation_passed"] is True
    assert m["reconciliation_max_abs_diff"] == 0.0


def test_dashboard_csv_round_trip(tmp_path):
    m = _run()
    path = str(tmp_path / "metrics.csv")
    flat = dashboard.write_dashboard_csv(m, path)
    with open(path) as fh:
        header, row = fh.read().strip().split("\n")
    assert "dq_score" in header
    assert str(flat["dq_score"]) in row
    assert str(flat["controls_failed"]) in row


def test_dashboard_json_shape(tmp_path):
    conn = data.build_db()
    results = controls.run_controls(conn)
    triaged = agent.triage_all(results)
    _, _, diff = profiling.reconcile_segment_outstanding(conn)
    m = dashboard.build_metrics(results, triaged, diff)
    path = str(tmp_path / "report.json")
    payload = dashboard.write_dashboard_json(m, results, triaged, path)
    assert len(payload["controls"]) == 11
    assert len(payload["triage"]) == 8
    assert payload["metrics"]["dq_score"] == round(3 / 11, 3)
