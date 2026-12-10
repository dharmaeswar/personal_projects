"""Tests for JSON/CSV reporting."""

import csv
import json

from pbm_pricing.data import baseline_prices, build_drug_table, total_plan_cost_cents
from pbm_pricing.optimizer import optimize_prices
from pbm_pricing.report import summarize, write_price_table_csv, write_summary_json


def _run(tmp_path):
    drugs = build_drug_table()
    baseline = baseline_prices(drugs)
    baseline_cost = total_plan_cost_cents(drugs, baseline.to_numpy())
    guarantee = 0.95 * baseline_cost / float(drugs["claims"].sum())
    result = optimize_prices(drugs, baseline_cost, guarantee)
    return drugs, baseline, result, summarize(drugs, baseline, result)


def test_summary_shape(tmp_path):
    _, _, _, summary = _run(tmp_path)
    assert summary["drugs"] == 12
    assert summary["total_claims"] == 27720
    assert summary["guarantee"]["guarantee_met"] is True
    assert summary["savings"]["savings_pct"] > 0
    assert len(summary["prices"]) == 12
    assert summary["binding_constraints"]


def test_summary_json_round_trip(tmp_path):
    _, _, _, summary = _run(tmp_path)
    path = tmp_path / "summary.json"
    write_summary_json(summary, str(path))
    reloaded = json.loads(path.read_text())
    assert reloaded == summary


def test_price_table_csv_round_trip(tmp_path):
    drugs, baseline, result, _ = _run(tmp_path)
    path = tmp_path / "prices.csv"
    write_price_table_csv(drugs, baseline, result, str(path))
    with open(path, newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 12
    assert set(rows[0]) >= {
        "drug_key",
        "name",
        "tier",
        "baseline_price_cents",
        "optimized_price_cents",
        "savings_cents",
    }


def test_demo_guarantee_flag_runs(tmp_path, monkeypatch):
    """--guarantee-frac 0.97 re-runs the demo with a looser guarantee."""
    import runpy
    import sys
    from pathlib import Path

    monkeypatch.chdir(tmp_path)
    demo = Path(__file__).resolve().parent.parent / "run_demo.py"
    sys.argv = ["run_demo.py", "--guarantee-frac", "0.97"]
    runpy.run_path(str(demo), run_name="__main__")
    assert (tmp_path / "pricing_summary.json").exists()
    assert (tmp_path / "price_table.csv").exists()
