"""Tests for the macro-strategy attribution module.

Golden values are hand-computed from the seeded demo book in
``perf.macro_attribution.demo_book``: portfolio return 0.40*0.05 +
0.20*0.02 + 0.25*(-0.04) + 0.15*0.08 = 0.026.
"""

import pytest

from perf.macro_attribution import (
    attribution_csv_rows,
    demo_book,
    macro_attribution,
    rfp_summary_text,
    top_drivers,
)


@pytest.fixture
def result():
    return macro_attribution(demo_book())


def test_portfolio_return_is_hand_computed(result):
    assert result["portfolio_return"] == pytest.approx(0.026)


def test_component_contributions(result):
    by_name = {r["name"]: r["contribution"] for r in result["components"]}
    assert by_name["US Rates Trend"] == pytest.approx(0.020)
    assert by_name["EU Rates Carry"] == pytest.approx(0.004)
    assert by_name["USD/JPY Momentum"] == pytest.approx(-0.010)
    assert by_name["Equity Index Mean Reversion"] == pytest.approx(0.012)


def test_market_groups_reconcile(result):
    groups = {g["group"]: g["contribution"]
              for g in result["groups"]["market"]}
    assert groups == {"Rates": pytest.approx(0.024),
                      "FX": pytest.approx(-0.010),
                      "Equities": pytest.approx(0.012)}
    assert sum(groups.values()) == pytest.approx(result["portfolio_return"])


def test_signal_groups_reconcile(result):
    groups = {g["group"]: g["contribution"]
              for g in result["groups"]["signal"]}
    assert groups == {"Trend": pytest.approx(0.010),
                      "Carry": pytest.approx(0.004),
                      "Mean reversion": pytest.approx(0.012)}
    assert sum(groups.values()) == pytest.approx(result["portfolio_return"])


def test_theme_groups_reconcile(result):
    groups = {g["group"]: g["contribution"]
              for g in result["groups"]["theme"]}
    assert groups == {"Monetary policy": pytest.approx(0.024),
                      "Dollar strength": pytest.approx(-0.010),
                      "Risk appetite": pytest.approx(0.012)}
    assert sum(groups.values()) == pytest.approx(result["portfolio_return"])


def test_group_share_arithmetic(result):
    rates = next(g for g in result["groups"]["market"]
                 if g["group"] == "Rates")
    assert rates["share"] == pytest.approx(0.024 / 0.026)
    assert rates["components"] == ["US Rates Trend", "EU Rates Carry"]


def test_top_drivers(result):
    drivers = top_drivers(result)
    assert drivers["top_contributors"][0] == ("US Rates Trend",
                                              pytest.approx(0.020))
    assert drivers["top_detractors"][0] == ("USD/JPY Momentum",
                                            pytest.approx(-0.010))
    assert all(c > 0 for _, c in drivers["top_contributors"])
    assert all(c < 0 for _, c in drivers["top_detractors"])


def test_rfp_text_quotes_the_numbers(result):
    text = rfp_summary_text(result, "Macro Strategies", "Q3 2026")
    assert "Macro Strategies returned 2.60% in Q3 2026." in text
    assert "US Rates Trend" in text
    assert "USD/JPY Momentum" in text
    assert "Rates" in text and "Monetary policy" in text


def test_csv_rows_reconcile_per_dimension(result):
    rows = attribution_csv_rows(result)
    assert rows[0] == ["dimension", "group", "contribution",
                       "share_of_return", "components"]
    for dim in ("market", "signal", "theme"):
        dim_rows = [r for r in rows[1:] if r[0] == dim]
        assert sum(float(r[2]) for r in dim_rows) == pytest.approx(0.026)


def test_weights_must_sum_to_one():
    book = demo_book()
    book[0] = dict(book[0], weight=0.30)
    with pytest.raises(ValueError):
        macro_attribution(book)


def test_empty_book_rejected():
    with pytest.raises(ValueError):
        macro_attribution([])


def test_missing_field_rejected():
    book = demo_book()
    bad = dict(book[0])
    del bad["theme"]
    with pytest.raises(ValueError):
        macro_attribution([bad] + book[1:])
