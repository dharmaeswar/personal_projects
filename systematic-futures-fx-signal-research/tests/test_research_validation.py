"""Tests for research_validation: rigor checks on seeded synthetic data."""

import numpy as np
import pandas as pd
import pytest

from sys_signal_research.equity_alpha import generate_equity_alpha_panel
from sys_signal_research.research_validation import (
    data_quality_report,
    fama_macbeth,
    multiple_testing,
    newey_west_tstat,
    research_validation_report,
    subperiod_stability,
    winsorize_cross_section,
)


def test_data_quality_clean_panel_passes():
    prices, _ = generate_equity_alpha_panel()
    report = data_quality_report(prices)
    assert report["missing_cells"] == 0
    assert report["non_positive_cells"] == 0
    assert report["verdict"] == "pass"


def test_data_quality_counts_injected_defects():
    prices, _ = generate_equity_alpha_panel()
    dirty = prices.copy()
    dirty.iloc[10, 0] = np.nan
    dirty.iloc[11, 1] = -5.0
    dirty.iloc[12, 2] = dirty.iloc[11, 2]  # stale carry-forward
    dirty.iloc[13, 3] = dirty.iloc[12, 3] * 2.0  # +100% extreme move
    report = data_quality_report(dirty)
    assert report["missing_cells"] == 1
    assert report["non_positive_cells"] == 1
    assert report["stale_cells"] >= 1
    assert report["extreme_move_cells"] >= 1
    assert report["verdict"] == "warn"


def test_data_quality_rejects_empty_panel():
    with pytest.raises(ValueError):
        data_quality_report(pd.DataFrame())


def test_winsorize_clips_cross_section_outliers():
    frame = pd.DataFrame({"a": [1.0, 1.0], "b": [2.0, 2.0],
                          "c": [3.0, 3.0], "d": [1000.0, 4.0]})
    clipped = winsorize_cross_section(frame, lower=0.0, upper=0.75)
    assert clipped.iloc[0].max() < 1000.0
    assert clipped.iloc[1].max() == pytest.approx(3.25)


def test_winsorize_rejects_bad_quantiles():
    with pytest.raises(ValueError):
        winsorize_cross_section(pd.DataFrame({"a": [1.0]}), lower=0.9, upper=0.1)


def test_newey_west_lag0_matches_naive_se():
    rng = np.random.default_rng(0)
    x = rng.normal(0.5, 1.0, size=200)
    out = newey_west_tstat(x, lags=0)
    assert out["mean"] == pytest.approx(x.mean())
    assert out["se"] == pytest.approx(x.std(ddof=0) / np.sqrt(200), rel=1e-9)
    assert out["t_stat"] > 3.0


def test_newey_west_se_grows_under_positive_autocorrelation():
    rng = np.random.default_rng(1)
    shocks = rng.normal(0.0, 1.0, size=500)
    ar = np.zeros(500)
    for i in range(1, 500):
        ar[i] = 0.8 * ar[i - 1] + shocks[i]
    naive = newey_west_tstat(ar, lags=0)
    hac = newey_west_tstat(ar, lags=10)
    assert hac["se"] > naive["se"]


def test_newey_west_rejects_short_series():
    with pytest.raises(ValueError):
        newey_west_tstat([1.0, 2.0])


def test_fama_macbeth_recovers_known_coefficient():
    rng = np.random.default_rng(2)
    days, stocks = 300, 50
    index = pd.bdate_range("2024-01-02", periods=days)
    cols = [f"S{i}" for i in range(stocks)]
    signal = pd.DataFrame(rng.normal(size=(days, stocks)), index=index, columns=cols)
    noise = pd.DataFrame(rng.normal(size=(days, stocks)), index=index, columns=cols)
    forward = 0.002 * signal + 0.01 * noise
    out = fama_macbeth({"signal": signal}, forward)
    assert out["signal"]["coef"] == pytest.approx(0.002, abs=0.0005)
    assert out["signal"]["t_stat"] > 3.0
    assert out["intercept"]["coef"] == pytest.approx(0.0, abs=0.0005)


def test_multiple_testing_bonferroni_and_bh():
    out = multiple_testing({"a": 0.001, "b": 0.04, "c": 0.5})
    assert out["a"]["bonferroni_p"] == pytest.approx(0.003)
    assert out["a"]["significant_bonferroni"]
    assert not out["b"]["significant_bonferroni"]
    assert out["b"]["bh_p"] == pytest.approx(0.06)
    assert not out["b"]["significant_bh"]
    assert out["c"]["bh_p"] == pytest.approx(0.5)


def test_multiple_testing_rejects_bad_pvalues():
    with pytest.raises(ValueError):
        multiple_testing({"a": 1.5})
    with pytest.raises(ValueError):
        multiple_testing({})


def test_subperiod_stability_flags_sign_flip():
    daily = pd.DataFrame({"stable": [0.1] * 100, "flips": [0.1] * 50 + [-0.1] * 50})
    out = subperiod_stability(daily)
    assert out["stable"]["sign_consistent"]
    assert not out["flips"]["sign_consistent"]
    assert out["flips"]["subperiod_means"] == pytest.approx([0.1, -0.1])


def test_research_validation_report_end_to_end():
    report = research_validation_report()
    assert report["data_quality"]["verdict"] == "pass"
    # Seeded panel has genuine value/quality drift: both should carry
    # positive Fama-MacBeth coefficients.
    assert report["fama_macbeth"]["value"]["coef"] > 0
    assert report["fama_macbeth"]["quality"]["coef"] > 0
    assert set(report["multiple_testing"]) == {"value", "quality", "momentum"}
    assert report["verdict"] in {"pass", "warn"}
    if report["verdict"] == "warn":
        assert report["verdict_reasons"]


def test_research_validation_report_is_reproducible():
    first = research_validation_report(seed=11)
    second = research_validation_report(seed=11)
    assert first["fama_macbeth"] == second["fama_macbeth"]
    assert first["verdict"] == second["verdict"]
