"""Tests for multi-asset product analytics.

Expected values are hand-computed from the seeded data in
product_analytics/data.py, so a passing run proves the KPI math,
peer ranking, validation, and reporting agree with the seed.
"""

from product_analytics.data import load_peer_returns, load_strategies
from product_analytics.kpi import (
    excess_return, flow_rate_pct, health_band, health_score, sharpe_like,
    strategy_kpis, suite_kpis,
)
from product_analytics.positioning import (
    percentile_rank, position_all, position_strategy, quartile,
)
from product_analytics.reporting import build_scorecard
from product_analytics.validation import clean_rows, validate_strategies

BALANCED = next(s for s in load_strategies()
                if s["name"] == "Balanced Growth 60/40")


def test_excess_return_and_flow_rate():
    assert excess_return(7.4, 6.9) == 0.5
    # 312 / 4820 = 6.47%
    assert flow_rate_pct(312.0, 4820.0) == 6.47
    assert flow_rate_pct(100.0, 0.0) == 0.0


def test_sharpe_like():
    # (7.4 - 4.0) / 11.2 = 0.30
    assert sharpe_like(7.4, 11.2) == 0.30
    assert sharpe_like(7.4, 0.0) is None


def test_health_score_balanced():
    # exc pts 62.5, flow pts clipped to 100, sharpe pts 30
    # 0.4*62.5 + 0.3*100 + 0.3*30 = 64.0
    assert health_score(BALANCED) == 64.0
    assert health_band(64.0) == "Watch"
    assert health_band(71.0) == "Strong"
    assert health_band(49.9) == "At Risk"


def test_strategy_kpis_balanced():
    k = strategy_kpis(BALANCED)
    assert k["excess_3y"] == 0.5
    assert k["excess_1y"] == 0.7
    assert k["health_score"] == 64.0
    assert k["health_band"] == "Watch"


def test_suite_kpis_totals():
    suite = suite_kpis(load_strategies())
    assert suite["strategies"] == 12
    assert suite["total_aum_usd_m"] == 61700.0
    assert suite["total_flow_usd_m"] == 2431.0
    assert suite["mean_excess_3y"] == 0.33


def test_percentile_and_quartile():
    peers = [4.1, 5.2, 5.8, 6.3, 6.9, 7.2, 7.7, 8.1, 8.6, 9.0]
    assert percentile_rank(7.4, peers) == 60.0
    assert percentile_rank(9.0, peers) == 100.0
    assert percentile_rank(4.0, peers) == 0.0
    assert percentile_rank(7.4, []) is None
    assert quartile(80.0) == 1
    assert quartile(60.0) == 2
    assert quartile(30.0) == 3
    assert quartile(10.0) == 4
    assert quartile(None) is None


def test_position_balanced_is_second_quartile():
    pos = position_strategy(BALANCED, load_peer_returns())
    assert pos["percentile"] == 60.0
    assert pos["quartile"] == 2
    assert pos["peer_median_3y"] == 7.05


def test_position_all_sorted_top_quartile_first():
    ranked = position_all(load_strategies(), load_peer_returns())
    assert len(ranked) == 12
    quartiles = [r["quartile"] for r in ranked]
    assert quartiles == sorted(quartiles)


def test_validation_clean_seed():
    assert validate_strategies(load_strategies()) == []


def test_validation_catches_bad_rows():
    rows = load_strategies()
    bad = dict(rows[0])
    bad["aum_usd_m"] = -5.0
    dup = dict(rows[1])
    missing = dict(rows[2])
    del missing["ret_3y"]
    unknown = dict(rows[3])
    unknown["asset_class"] = "Crypto"
    pricey = dict(rows[4])
    pricey["expense_ratio_pct"] = 2.5
    issues = validate_strategies([bad, rows[1], dup, missing, unknown, pricey])
    messages = [i["message"] for i in issues]
    assert any("AUM must be positive" in m for m in messages)
    assert any("duplicate strategy name" in m for m in messages)
    assert any("missing value for ret_3y" in m for m in messages)
    assert any("unknown asset class" in m for m in messages)
    assert any("expense ratio 2.5%" in m for m in messages)


def test_clean_rows_drops_error_rows_only():
    rows = load_strategies()
    bad = dict(rows[0])
    bad["aum_usd_m"] = -5.0
    valid, issues = clean_rows([bad] + rows[1:])
    assert len(valid) == 11
    assert any(i["severity"] == "error" for i in issues)


def test_scorecard_covers_all_strategies(tmp_path):
    rows = build_scorecard(load_strategies(), load_peer_returns())
    assert len(rows) == 12
    assert rows[0]["health_score"] >= rows[-1]["health_score"]
    for row in rows:
        assert row["recommendation"]
        assert row["peer_quartile"] in (1, 2, 3, 4)
