"""Golden-value regression tests for equity attribution and risk decomposition.

Every golden value below is hand-computed from the definitions in
perf/equity_attribution.py:

- Brinson: benchmark 60% sector A at 10% and 40% sector B at 2% gives a
  6.8% benchmark return; the portfolio (70% A at 12%, 30% B at 3%)
  returns 9.3%, so excess is 2.5% = 0.8% allocation + 1.6% selection
  + 0.1% interaction.
- Risk decomposition: weights 0.6/0.4, loadings 1.0/0.5 on one factor
  with variance 0.04, specific variances 0.01/0.0225. Factor exposure
  0.8, factor variance 0.0256, specific variance 0.0072, total 0.0328.
- Stock-selection scores: value [1, 0, -1] and momentum [0.5, -0.5, 0]
  z-score to +/-sqrt(3/2); with weights 0.6/0.4 the composites are
  sqrt(3/2), -0.4*sqrt(3/2) and -0.6*sqrt(3/2).
- Tracking error: active weights +0.1/-0.1 on the covariance matrix
  [[0.05, 0.02], [0.02, 0.0325]] give variance 0.000425.
"""

import math

import pytest

from perf.equity_attribution import (
    brinson_attribution,
    information_coefficient,
    risk_decomposition,
    stock_selection_scores,
    tracking_error,
)

SECTORS = [
    {"sector": "A", "portfolio_weight": 0.7, "benchmark_weight": 0.6,
     "portfolio_return": 0.12, "benchmark_return": 0.10},
    {"sector": "B", "portfolio_weight": 0.3, "benchmark_weight": 0.4,
     "portfolio_return": 0.03, "benchmark_return": 0.02},
]


def test_brinson_totals_reconcile_to_excess_return():
    result = brinson_attribution(SECTORS)
    assert result["benchmark_return"] == pytest.approx(0.068)
    assert result["portfolio_return"] == pytest.approx(0.093)
    assert result["excess_return"] == pytest.approx(0.025)
    assert result["allocation"] == pytest.approx(0.008)
    assert result["selection"] == pytest.approx(0.016)
    assert result["interaction"] == pytest.approx(0.001)
    assert (result["allocation"] + result["selection"]
            + result["interaction"]) == pytest.approx(0.025)


def test_brinson_per_sector_effects():
    rows = {r["sector"]: r
            for r in brinson_attribution(SECTORS)["sectors"]}
    assert rows["A"]["allocation"] == pytest.approx(0.0032)
    assert rows["A"]["selection"] == pytest.approx(0.012)
    assert rows["A"]["interaction"] == pytest.approx(0.002)
    assert rows["B"]["allocation"] == pytest.approx(0.0048)
    assert rows["B"]["selection"] == pytest.approx(0.004)
    assert rows["B"]["interaction"] == pytest.approx(-0.001)


def test_brinson_zero_active_weights_give_zero_effects():
    flat = [
        {"sector": "A", "portfolio_weight": 0.6, "benchmark_weight": 0.6,
         "portfolio_return": 0.10, "benchmark_return": 0.10},
        {"sector": "B", "portfolio_weight": 0.4, "benchmark_weight": 0.4,
         "portfolio_return": 0.02, "benchmark_return": 0.02},
    ]
    result = brinson_attribution(flat)
    assert result["excess_return"] == pytest.approx(0.0)
    assert result["allocation"] == pytest.approx(0.0)
    assert result["selection"] == pytest.approx(0.0)
    assert result["interaction"] == pytest.approx(0.0)


def test_brinson_rejects_weights_not_summing_to_one():
    bad = [dict(SECTORS[0], portfolio_weight=0.8), SECTORS[1]]
    with pytest.raises(ValueError):
        brinson_attribution(bad)


def test_risk_decomposition_variance_split():
    result = risk_decomposition(
        [0.6, 0.4], [[1.0], [0.5]], [[0.04]], [0.01, 0.0225])
    assert result["factor_variance"] == pytest.approx(0.0256)
    assert result["specific_variance"] == pytest.approx(0.0072)
    assert result["total_variance"] == pytest.approx(0.0328)
    assert result["total_volatility"] == pytest.approx(math.sqrt(0.0328))
    assert result["factor_share"] == pytest.approx(0.0256 / 0.0328)
    assert result["specific_share"] == pytest.approx(0.0072 / 0.0328)
    assert result["factor_contributions"] == pytest.approx([0.0256])


def test_risk_decomposition_asset_contributions_sum_to_total():
    result = risk_decomposition(
        [0.6, 0.4], [[1.0], [0.5]], [[0.04]], [0.01, 0.0225])
    assert result["asset_variance_contributions"] == pytest.approx(
        [0.0228, 0.01])
    assert sum(result["asset_variance_contributions"]) == pytest.approx(
        result["total_variance"])


def test_risk_decomposition_rejects_mismatched_inputs():
    with pytest.raises(ValueError):
        risk_decomposition([0.6, 0.4], [[1.0]], [[0.04]], [0.01, 0.0225])
    with pytest.raises(ValueError):
        risk_decomposition([0.6, 0.4], [[1.0], [0.5]], [[0.04, 0.0]],
                            [0.01, 0.0225])


def test_stock_selection_scores_golden_values():
    stocks = [
        {"ticker": "AAA", "factors": {"value": 1.0, "momentum": 0.5}},
        {"ticker": "BBB", "factors": {"value": 0.0, "momentum": -0.5}},
        {"ticker": "CCC", "factors": {"value": -1.0, "momentum": 0.0}},
    ]
    scored = stock_selection_scores(stocks, {"value": 0.6, "momentum": 0.4})
    assert scored[0][0] == "AAA"
    assert scored[0][1] == pytest.approx(math.sqrt(1.5))
    assert scored[1][1] == pytest.approx(-0.4 * math.sqrt(1.5))
    assert scored[2][1] == pytest.approx(-0.6 * math.sqrt(1.5))


def test_stock_selection_flat_factor_scores_zero():
    stocks = [
        {"ticker": "AAA", "factors": {"value": 2.0}},
        {"ticker": "BBB", "factors": {"value": 2.0}},
    ]
    scored = stock_selection_scores(stocks, {"value": 1.0})
    assert [s for _, s in scored] == pytest.approx([0.0, 0.0])


def test_information_coefficient_perfect_and_reversed():
    assert information_coefficient([1, 2, 3], [0.01, 0.02, 0.03]) == \
        pytest.approx(1.0)
    assert information_coefficient([1, 2, 3], [0.03, 0.02, 0.01]) == \
        pytest.approx(-1.0)


def test_information_coefficient_rejects_bad_inputs():
    with pytest.raises(ValueError):
        information_coefficient([1, 2], [0.01])
    with pytest.raises(ValueError):
        information_coefficient([1], [0.01])
    with pytest.raises(ValueError):
        information_coefficient([1, 1, 1], [0.01, 0.02, 0.03])


def test_tracking_error_golden_value():
    cov = [[0.05, 0.02], [0.02, 0.0325]]
    assert tracking_error([0.1, -0.1], cov) == pytest.approx(
        math.sqrt(0.000425))
    assert tracking_error([0.0, 0.0], cov) == pytest.approx(0.0)


def test_tracking_error_rejects_bad_matrix():
    with pytest.raises(ValueError):
        tracking_error([0.1, -0.1], [[0.05, 0.02]])
