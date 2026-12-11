"""Tests for commodities.pnl: timeseries QC + PnL explain."""

from commodities.pnl import daily_pnl_series, pnl_explain, validate_timeseries

BOOK = [
    {"type": "future", "commodity": "WTI", "qty": 100.0},
    {"type": "call", "commodity": "WTI", "qty": 50.0, "strike": 80.0, "T": 0.25, "sigma": 0.30},
    {"type": "put", "commodity": "NG", "qty": -20.0, "strike": 3.0, "T": 0.25, "sigma": 0.45},
]
PREV = {"WTI": 78.0, "NG": 2.9}
R = 0.04


def test_clean_timeseries_has_no_issues():
    rows = [
        {"date": "2026-12-08", "commodity": "WTI", "futures": 78.0, "vol": 0.30},
        {"date": "2026-12-09", "commodity": "WTI", "futures": 79.1, "vol": 0.31},
        {"date": "2026-12-10", "commodity": "WTI", "futures": 78.4, "vol": 0.29},
    ]
    assert validate_timeseries(rows) == []


def test_qc_flags_duplicate_nonpositive_and_stale():
    rows = [
        {"date": "2026-12-08", "commodity": "WTI", "futures": 78.0, "vol": 0.30},
        {"date": "2026-12-08", "commodity": "WTI", "futures": 78.0, "vol": 0.30},
        {"date": "2026-12-09", "commodity": "WTI", "futures": 78.0, "vol": -0.1},
        {"date": "2026-12-07", "commodity": "NG", "futures": 0.0, "vol": 0.4},
    ]
    issues = validate_timeseries(rows)
    assert any("duplicate" in i for i in issues)
    assert any("stale" in i for i in issues)
    assert any("non-positive vol" in i for i in issues)
    assert any("non-positive futures" in i for i in issues)


def test_qc_flags_out_of_order():
    rows = [
        {"date": "2026-12-09", "commodity": "WTI", "futures": 79.0, "vol": 0.3},
        {"date": "2026-12-08", "commodity": "WTI", "futures": 78.0, "vol": 0.3},
    ]
    assert any("out-of-order" in i for i in validate_timeseries(rows))


def test_futures_only_pnl_is_all_delta():
    book = [{"type": "future", "commodity": "WTI", "qty": 100.0}]
    ex = pnl_explain(book, {"WTI": 78.0}, {"WTI": 80.0}, R)
    assert ex["actual_pnl"] == 200.0
    assert ex["delta"] == 200.0
    assert ex["residual"] == 0.0


def test_small_move_explains_well():
    ex = pnl_explain(BOOK, PREV, {"WTI": 78.4, "NG": 2.93}, R)
    assert abs(ex["residual"]) < 0.02 * max(1.0, abs(ex["actual_pnl"])) + 1.0
    assert ex["explained"] == round(ex["delta"] + ex["gamma"] + ex["vega"] + ex["theta"], 2)


def test_vol_shift_shows_up_in_vega():
    flat = pnl_explain(BOOK, PREV, PREV, R)
    bumped = pnl_explain(BOOK, PREV, PREV, R, vol_shifts={"WTI": 0.02})
    assert bumped["vega"] > 0  # long WTI calls gain from vol up
    assert bumped["actual_pnl"] > flat["actual_pnl"]


def test_theta_is_negative_for_long_options():
    book = [BOOK[1]]
    ex = pnl_explain(book, PREV, PREV, R, days=1.0)
    assert ex["theta"] < 0
    assert ex["actual_pnl"] < 0


def test_big_move_leaves_bigger_residual_than_small_move():
    small = pnl_explain(BOOK, PREV, {"WTI": 78.2, "NG": 2.91}, R)
    big = pnl_explain(BOOK, PREV, {"WTI": 90.0, "NG": 3.6}, R)
    assert abs(big["residual"]) > abs(small["residual"])


def test_daily_series_cumulative_and_breaks():
    history = [PREV, {"WTI": 78.5, "NG": 2.95}, {"WTI": 95.0, "NG": 4.0}]
    rows = daily_pnl_series(BOOK, history, R, break_threshold=10.0)
    assert len(rows) == 2
    assert rows[1]["cumulative_pnl"] == round(rows[0]["actual_pnl"] + rows[1]["actual_pnl"], 2)
    assert rows[1]["is_break"] is True  # huge jump: Taylor approx breaks down
