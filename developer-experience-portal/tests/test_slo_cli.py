"""Tests for SLO checks, load-test summaries and the CLI."""

import json
import subprocess
import sys

import pytest

from devex_portal.slo import SloChecker, SloError, load_test_summary


def test_slo_all_pass():
    result = SloChecker(250, 1.0).check(180, 0.4)
    assert result["verdict"] == "PASS"
    assert result["latency"]["verdict"] == "PASS"
    assert result["error_rate"]["verdict"] == "PASS"


def test_slo_latency_breach_only():
    result = SloChecker(250, 1.0).check(320, 0.4)
    assert result["verdict"] == "FAIL"
    assert result["latency"]["verdict"] == "FAIL"
    assert result["error_rate"]["verdict"] == "PASS"


def test_slo_error_breach_only():
    result = SloChecker(250, 1.0).check(180, 2.5)
    assert result["verdict"] == "FAIL"
    assert result["error_rate"]["verdict"] == "FAIL"


def test_slo_exactly_at_target_passes():
    assert SloChecker(250, 1.0).check(250, 1.0)["verdict"] == "PASS"


def test_slo_negative_observation_rejected():
    with pytest.raises(SloError):
        SloChecker(250, 1.0).check(-5, 0.4)


def test_load_test_summary_pass():
    summary = load_test_summary(10000, 180, 25, 250, 1.0)
    assert summary["error_pct"] == 0.25
    assert summary["verdict"] == "PASS"


def test_load_test_summary_sla_fail():
    summary = load_test_summary(10000, 400, 25, 250, 1.0)
    assert summary["verdict"] == "FAIL"


def test_load_test_errors_above_requests_rejected():
    with pytest.raises(SloError):
        load_test_summary(10, 300, 11, 250, 1.0)


def _run_cli(*argv):
    return subprocess.run(
        [sys.executable, "-m", "devex_portal.cli", *argv],
        capture_output=True, text=True, cwd=".",
    )


def test_cli_gate_evaluate_passes_fixture(tmp_path):
    proc = _run_cli("gate-evaluate", "--file", "fixtures/pipeline-run.json")
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["verdict"] == "PASS"


def test_cli_slo_check_pass_and_fail():
    ok = _run_cli("slo-check", "--p95-ms", "180", "--error-rate-pct", "0.4")
    assert ok.returncode == 0
    assert json.loads(ok.stdout)["verdict"] == "PASS"
    bad = _run_cli("slo-check", "--p95-ms", "900", "--error-rate-pct", "0.4")
    assert bad.returncode == 1
    assert json.loads(bad.stdout)["verdict"] == "FAIL"


def test_cli_catalog_list_filters_by_owner(tmp_path):
    proc = _run_cli("catalog-list", "--file", "fixtures/catalog.json",
                    "--owner", "builders-enablement")
    assert proc.returncode == 0
    names = [s["name"] for s in json.loads(proc.stdout)["services"]]
    assert names == ["developer-portal"]


def test_cli_template_scaffold_renders_files():
    proc = _run_cli("template-scaffold", "react-frontend",
                    "--input", "service_name=developer-portal",
                    "--input", "owner=builders-enablement")
    assert proc.returncode == 0
    assert "src/App.tsx" in json.loads(proc.stdout)["files"]


def test_cli_bad_input_exits_2():
    proc = _run_cli("template-scaffold", "no-such-template",
                    "--input", "service_name=x")
    assert proc.returncode == 2
    assert "error" in proc.stderr
