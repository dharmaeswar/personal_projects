"""Tests for the regression runner and baseline comparison."""

import json
import os
import tempfile

from assistant_eval.report import compare_with_baseline, run_eval, write_report


def test_run_eval_shape_and_gates():
    report = run_eval()
    assert report["n_conversations"] == 48
    assert report["n_dev"] == 36
    assert report["n_test"] == 12
    assert 0.0 <= report["hallucination_rate_test"] <= 1.0
    assert report["taxonomy_clusters"] >= 1
    assert len(report["worst_intents"]) == 3
    assert set(report["gates"]) == {"task_success", "hallucination", "kappa", "containment"}
    assert isinstance(report["gate_pass"], bool)


def test_compare_detects_regression():
    report = run_eval()
    worse = json.loads(json.dumps(report))
    worse["task_metrics"]["task_success_rate"] = 0.0
    result = compare_with_baseline(report, worse)
    assert result["regressions"] == []
    result2 = compare_with_baseline(worse, report)
    assert any(r["metric"] == "task_success_rate" for r in result2["regressions"])


def test_compare_without_baseline():
    assert compare_with_baseline(run_eval(), None) == {"baseline": None, "regressions": []}


def test_write_report_round_trips():
    report = run_eval()
    with tempfile.TemporaryDirectory() as d:
        jp, tp = os.path.join(d, "r.json"), os.path.join(d, "r.txt")
        write_report(report, jp, tp)
        with open(jp, encoding="utf-8") as f:
            assert json.load(f)["n_conversations"] == 48
        with open(tp, encoding="utf-8") as f:
            text = f.read()
        assert "Digital Assistant Eval Report" in text
        assert "Gates passed" in text
