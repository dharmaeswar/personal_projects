"""Tests for the PPNR model validation module."""

import numpy as np
import pandas as pd
import pytest

from ccar_validation.ppnr import (
    PPNR_COMPONENTS,
    PPNR_DRIVERS,
    PPNR_SCENARIOS,
    PPNRBenchmark,
    PPNRModel,
    backtest_ppnr,
    benchmark_ppnr,
    build_ppnr_section,
    component_sensitivity,
    documentation_pack,
    generate_ppnr_history,
    ppnr_train_test_split,
    scenario_forecast_ppnr,
    scenario_ordering_ok,
    scenario_totals,
    sensitivity_checks,
)


def _fitted():
    history = generate_ppnr_history()
    train, test = ppnr_train_test_split(history)
    model = PPNRModel().fit(train)
    return history, train, test, model


def test_history_shape_and_identity():
    history = generate_ppnr_history()
    assert len(history) == 40
    assert list(history.columns)[:5] == ["quarter"] + PPNR_DRIVERS
    for comp in PPNR_COMPONENTS:
        assert comp in history.columns
    recomputed = (history["net_interest_income"] + history["noninterest_income"]
                  - history["noninterest_expense"])
    assert np.allclose(history["ppnr"], recomputed)
    # Same seed reproduces the same history.
    assert generate_ppnr_history().equals(history)


def test_split_is_chronological():
    history = generate_ppnr_history()
    train, test = ppnr_train_test_split(history)
    assert len(train) == 32 and len(test) == 8
    assert train["quarter"].max() < test["quarter"].min()


def test_model_predicts_all_components():
    _, train, _, model = _fitted()
    comps = model.predict_components(train)
    assert list(comps.columns) == PPNR_COMPONENTS
    assert len(comps) == len(train)
    assert np.all(np.isfinite(comps.to_numpy()))
    ppnr = model.predict(train)
    assert len(ppnr) == len(train)
    assert np.all(np.isfinite(ppnr))


def test_scenario_forecast_has_nine_quarters():
    _, _, _, model = _fitted()
    for name in PPNR_SCENARIOS:
        frame = scenario_forecast_ppnr(model, name)
        assert len(frame) == 9
        assert frame["quarter"].tolist() == list(range(1, 10))
        assert np.all(np.isfinite(frame["ppnr"].to_numpy()))
    with pytest.raises(ValueError):
        scenario_forecast_ppnr(model, "not_a_scenario")


def test_scenario_ordering_baseline_above_stress():
    _, _, _, model = _fitted()
    totals = scenario_totals(model)
    assert set(totals) == set(PPNR_SCENARIOS)
    assert scenario_ordering_ok(totals), totals


def test_sensitivity_signs_match_economic_priors():
    _, train, _, model = _fitted()
    table = component_sensitivity(model, train)
    assert len(table) == 5
    checks = sensitivity_checks(table)
    assert checks["nii_falls_with_unemployment"], table
    assert checks["noninterest_income_falls_with_unemployment"], table
    assert checks["expense_nearly_flat"], table
    assert checks["ppnr_falls_with_unemployment"], table


def test_backtest_beats_benchmark_and_covers():
    _, train, test, model = _fitted()
    backtest = backtest_ppnr(model, test)
    assert backtest["n_test_quarters"] == 8
    assert backtest["ppnr_mae"] > 0
    assert 0.0 <= backtest["coverage_95pct"] <= 1.0
    bench = benchmark_ppnr(model, PPNRBenchmark().fit(train), test)
    assert bench["model_beats_benchmark"], bench


def test_documentation_pack_has_no_material_findings_on_clean_run():
    _, train, test, model = _fitted()
    totals = scenario_totals(model)
    sens = sensitivity_checks(component_sensitivity(model, train))
    backtest = backtest_ppnr(model, test)
    bench = benchmark_ppnr(model, PPNRBenchmark().fit(train), test)
    pack = documentation_pack(model, totals, backtest, bench, sens)
    assert pack["purpose"] and pack["methodology"] and pack["data_and_limitations"]
    assert pack["findings"] == [
        "No material findings: scenario ordering, sensitivity, "
        "coverage and benchmarking all pass. Monitor quarterly and "
        "re-validate if the expense base shifts."
    ]


def test_documentation_pack_flags_broken_ordering():
    _, train, test, model = _fitted()
    totals = {"baseline": 100.0, "adverse": 200.0, "severely_adverse": 50.0}
    sens = sensitivity_checks(component_sensitivity(model, train))
    backtest = backtest_ppnr(model, test)
    bench = benchmark_ppnr(model, PPNRBenchmark().fit(train), test)
    pack = documentation_pack(model, totals, backtest, bench, sens)
    assert any(f.startswith("F-01") for f in pack["findings"])


def test_build_ppnr_section_reports_passes():
    model = PPNRModel()
    section = build_ppnr_section(model)
    assert "PPNR MODEL VALIDATION" in section
    assert "Scenario ordering" in section and "PASS" in section
    assert "Model documentation pack" in section
    assert "No material findings" in section
