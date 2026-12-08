"""Tests for pipeline runs and the release quality gate."""

import pytest

from devex_portal.pipelines import GateError, PipelineRun, QualityGate

CLEAN = {
    "service": "developer-portal",
    "run_id": "run-1042",
    "unit": {"passed": 214, "failed": 0},
    "integration": {"passed": 38, "failed": 0},
    "e2e": {"passed": 12, "failed": 0},
    "coverage_pct": 87,
    "critical_vulns": 0,
}


def _run(**overrides):
    data = dict(CLEAN)
    data.update(overrides)
    return PipelineRun(
        data["service"], data["run_id"], data["unit"], data["integration"],
        data["e2e"], data["coverage_pct"], data["critical_vulns"])


def test_totals_add_up_across_stages():
    run = _run()
    assert run.total_passed() == 264
    assert run.total_failed() == 0


def test_clean_run_passes_gate():
    result = QualityGate().evaluate(_run())
    assert result["verdict"] == "PASS"
    assert result["failed_rules"] == []


def test_one_failed_test_fails_gate_and_names_rule():
    run = _run(unit={"passed": 213, "failed": 1})
    result = QualityGate().evaluate(run)
    assert result["verdict"] == "FAIL"
    assert any("failed-tests" in r for r in result["failed_rules"])


def test_e2e_failure_also_fails_gate():
    run = _run(e2e={"passed": 11, "failed": 1})
    assert QualityGate().evaluate(run)["verdict"] == "FAIL"


def test_coverage_below_floor_fails_gate():
    run = _run(coverage_pct=79)
    result = QualityGate().evaluate(run)
    assert result["verdict"] == "FAIL"
    assert any("coverage" in r for r in result["failed_rules"])


def test_coverage_exactly_at_floor_passes():
    assert QualityGate().evaluate(_run(coverage_pct=80))["verdict"] == "PASS"


def test_critical_vuln_fails_gate():
    run = _run(critical_vulns=1)
    result = QualityGate().evaluate(run)
    assert result["verdict"] == "FAIL"
    assert any("vulnerabilities" in r for r in result["failed_rules"])


def test_multiple_failures_all_named():
    run = _run(unit={"passed": 200, "failed": 3}, coverage_pct=60,
               critical_vulns=2)
    result = QualityGate().evaluate(run)
    assert result["verdict"] == "FAIL"
    assert len(result["failed_rules"]) == 3


def test_custom_coverage_floor():
    assert QualityGate(min_coverage_pct=90).evaluate(
        _run(coverage_pct=87))["verdict"] == "FAIL"
    assert QualityGate(min_coverage_pct=85).evaluate(
        _run(coverage_pct=87))["verdict"] == "PASS"


def test_negative_counts_rejected():
    with pytest.raises(GateError):
        _run(unit={"passed": 10, "failed": -1})


def test_coverage_out_of_range_rejected():
    with pytest.raises(GateError):
        _run(coverage_pct=101)
    with pytest.raises(GateError):
        _run(coverage_pct=-1)


def test_to_dict_round_trip():
    data = _run().to_dict()
    assert data["service"] == "developer-portal"
    assert data["unit"] == {"passed": 214, "failed": 0}
    assert data["coverage_pct"] == 87
