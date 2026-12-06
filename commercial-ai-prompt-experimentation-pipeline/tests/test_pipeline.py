import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from prompt_lab.pipeline import run
from prompt_lab.metrics import record_experiment, portfolio_metrics


def test_full_pipeline_end_to_end():
    with tempfile.TemporaryDirectory() as tmp:
        result = run(tmp)
        assert result["loaded"] == {"products": 6, "hcps": 40, "calls": 240}
        assert result["quarantined"] == {"products": 0, "hcps": 0, "calls": 0}
        assert all(c["status"] == "PASS" for c in result["recon"])
        assert result["gate"]["gate_pass"] is True
        assert len(result["portfolio"]) == 3
        assert result["registry_entries"] == 1
        for name in ("dashboard.md", "portfolio_metrics.csv",
                     "mart_call_activity.json", "experiment_registry.json",
                     "commercial_ai.db"):
            assert os.path.exists(os.path.join(tmp, name)), name
        dashboard = open(os.path.join(tmp, "dashboard.md")).read()
        assert "Change gate" in dashboard and "PASS" in dashboard


def test_registry_appends_entries():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "registry.json")
        record_experiment(path, {"winner": ["few-shot", "full"]})
        entries = record_experiment(path, {"winner": ["structured", "full"]})
        assert len(entries) == 2
        assert entries[0]["winner"] == ["few-shot", "full"]
        assert entries[1]["winner"] == ["structured", "full"]


def test_portfolio_metrics_cover_three_use_cases():
    results = {("structured", "full"): {"mean_score": 0.9, "grounded_rate": 1.0},
               ("few-shot", "full"): {"mean_score": 0.95, "grounded_rate": 1.0},
               ("chain-of-thought", "full"): {"mean_score": 0.85, "grounded_rate": 1.0},
               ("structured", "product"): {"mean_score": 0.88, "grounded_rate": 1.0},
               ("few-shot", "product"): {"mean_score": 0.92, "grounded_rate": 1.0}}
    gate = {"winner": ("few-shot", "full"), "gate_pass": True}
    rows = portfolio_metrics(results, gate)
    assert [r["use_case"] for r in rows] == ["call summaries", "sample follow-ups",
                                             "territory briefs"]
    assert all(r["gate"] == "PASS" for r in rows)
    assert rows[0]["mean_score"] == 0.925
