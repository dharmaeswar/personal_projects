import random

import pytest

from etf_analytics.hedge import (
    fit_hedge_ratios,
    hedge_notional,
    residual_risk_pct,
)


def _seeded_series(days=60, seed=11):
    rng = random.Random(seed)
    rates, credit, sec, etf = [], [], [], []
    for _ in range(days):
        r = rng.gauss(0, 0.004)
        c = rng.gauss(0, 0.006)
        s = rng.gauss(0, 0.005)
        e = 0.60 * r + 0.35 * c + 0.20 * s + rng.gauss(0, 0.0015)
        rates.append(r)
        credit.append(c)
        sec.append(s)
        etf.append(e)
    return etf, {"rates": rates, "credit": credit, "securitized": sec}


def test_ratios_recover_true_loadings():
    etf, factors = _seeded_series()
    fit = fit_hedge_ratios(etf, factors)
    assert fit["rates"] == pytest.approx(0.60, abs=0.08)
    assert fit["credit"] == pytest.approx(0.35, abs=0.08)
    assert fit["securitized"] == pytest.approx(0.20, abs=0.08)


def test_r_squared_high_when_factors_explain_returns():
    etf, factors = _seeded_series()
    fit = fit_hedge_ratios(etf, factors)
    assert fit["r_squared"] > 0.75


def test_r_squared_low_when_returns_are_noise():
    rng = random.Random(3)
    etf = [rng.gauss(0, 0.005) for _ in range(60)]
    factors = {
        "rates": [rng.gauss(0, 0.004) for _ in range(60)],
        "credit": [rng.gauss(0, 0.006) for _ in range(60)],
        "securitized": [rng.gauss(0, 0.005) for _ in range(60)],
    }
    fit = fit_hedge_ratios(etf, factors)
    assert fit["r_squared"] < 0.30


def test_mismatched_lengths_rejected():
    with pytest.raises(ValueError):
        fit_hedge_ratios([0.01] * 20, {"rates": [0.01] * 19,
                                       "credit": [0.01] * 20,
                                       "securitized": [0.01] * 20})


def test_collinear_factors_rejected():
    series = [0.001 * i for i in range(20)]
    with pytest.raises(ValueError):
        fit_hedge_ratios(series, {"rates": series, "credit": series,
                                  "securitized": series})


def test_hedge_notional_scales_with_ratio():
    assert hedge_notional(1_000_000, 0.6) == 600_000


def test_residual_risk_is_unexplained_share():
    assert residual_risk_pct(0.90) == 10.0
    assert residual_risk_pct(1.0) == 0.0
