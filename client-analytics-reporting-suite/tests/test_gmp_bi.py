import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from client_analytics import gmp_bi


def test_generate_deterministic_and_counts():
    a, b = gmp_bi.generate(), gmp_bi.generate()
    assert a == b
    assert len(a) == 6 * 3 * 20 + 4  # months x lines x 20 + planted faults


def test_validation_quarantines_planted_faults():
    valid, exceptions = gmp_bi.validate(gmp_bi.generate())
    assert len(valid) == 360
    checks = {(e["batch_id"], e["check"]) for e in exceptions}
    assert ("BAT-999901", "non_positive_units") in checks
    assert ("BAT-999902", "missing_cycle_days") in checks
    assert ("BAT-999904", "unknown_line") in checks
    assert any(c == "duplicate_batch_id" for _, c in checks)


def test_kpis_use_valid_rows_only():
    valid, _ = gmp_bi.validate(gmp_bi.generate())
    kpi = gmp_bi.kpis(valid)
    assert kpi["overall"]["batches"] == 360
    assert sum(v["batches"] for v in kpi["by_line"].values()) == 360
    assert sum(v["batches"] for v in kpi["by_month"].values()) == 360
    # RFT and deviation rate are complements by construction.
    assert abs(kpi["overall"]["right_first_time_pct"]
               + kpi["overall"]["deviation_rate_pct"] - 100.0) < 0.02


def test_scenario_model_assumptions_and_tradeoffs():
    valid, _ = gmp_bi.validate(gmp_bi.generate())
    overall = gmp_bi.kpis(valid)["overall"]
    scen = {s["scenario"]: s for s in gmp_bi.scenario_model(overall)}
    assert scen["base"]["projected_batches"] == overall["batches"]
    assert scen["upside"]["projected_batches"] > overall["batches"]
    assert scen["downside"]["projected_batches"] < overall["batches"]
    assert scen["upside"]["deviation_rate_pct"] < overall["deviation_rate_pct"]
    assert scen["downside"]["avg_cycle_days"] > overall["avg_cycle_days"]
    assert all(s["recommendation"] for s in scen.values())
    assert scen["upside"]["assumptions"]["added_cost"] == 250000.0


def test_diagnose_names_weakest_line():
    valid, _ = gmp_bi.validate(gmp_bi.generate())
    kpi = gmp_bi.kpis(valid)
    diag = gmp_bi.diagnose(kpi)
    assert diag["weakest_rft_pct"] <= diag["strongest_rft_pct"]
    assert diag["weakest_line"] in gmp_bi.LINES


def test_export_writes_data_product(tmp_path):
    valid, exceptions = gmp_bi.validate(gmp_bi.generate())
    kpi = gmp_bi.kpis(valid)
    files = gmp_bi.export(str(tmp_path), kpi,
                          gmp_bi.scenario_model(kpi["overall"]), exceptions)
    assert set(files) == {"gmp_kpi_by_line.csv", "gmp_scenarios.csv",
                          "gmp_exceptions.csv", "gmp_summary.txt"}
    for name in files:
        assert (tmp_path / name).stat().st_size > 0
    assert "Scenarios" in (tmp_path / "gmp_summary.txt").read_text()
