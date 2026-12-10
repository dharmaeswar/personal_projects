"""Tests for fund-flow and crowding research."""

import numpy as np
import pandas as pd
import pytest

from sys_signal_research.data import daily_returns, generate_prices
from sys_signal_research.flows import (
    crowding,
    crowding_flag,
    flow_momentum_signal,
    flow_signal_hit_rate,
    flows_report,
    generate_fund_flows,
)


@pytest.fixture(scope="module")
def prices():
    return generate_prices(seed=42)


@pytest.fixture(scope="module")
def flows(prices):
    return generate_fund_flows(prices)


@pytest.fixture(scope="module")
def rets(prices):
    return daily_returns(prices)


def test_fund_flows_are_seeded_and_reproducible(prices):
    first = generate_fund_flows(prices)
    pd.testing.assert_frame_equal(first, generate_fund_flows(prices))
    other = generate_fund_flows(prices, seed=99)
    assert not other.equals(first)
    assert list(first.columns) == list(prices.columns)


def test_flow_signal_is_bounded_and_warms_up(flows):
    sig = flow_momentum_signal(flows)
    assert ((sig >= -1.0) & (sig <= 1.0)).all().all()
    # No score until a full 63-day window plus 252 days of history.
    assert (sig.iloc[:313] == 0.0).all().all()
    assert (sig.iloc[313:] != 0.0).any().any()


def test_flow_signal_has_no_lookahead(flows):
    sig = flow_momentum_signal(flows)
    changed = flows.copy()
    changed.iloc[-1] = changed.iloc[-1] * 10
    sig_changed = flow_momentum_signal(changed)
    pd.testing.assert_frame_equal(sig.iloc[:-1], sig_changed.iloc[:-1])


def test_crowding_is_bounded_and_varies(rets):
    crowd = crowding(rets)
    clean = crowd.dropna()
    assert len(clean) > 1000
    assert ((clean >= -1.0) & (clean <= 1.0)).all()
    assert clean.std() > 0
    assert crowd.iloc[:62].isna().all()


def test_crowding_flag_matches_threshold(rets):
    crowd = crowding(rets)
    flag = crowding_flag(crowd, threshold=0.5)
    assert flag.dtype == bool
    assert (flag == (crowd >= 0.5).fillna(False)).all()
    assert flag.mean() < 0.5  # most days are not crowded on this panel


def test_flow_signal_hit_rate_is_a_share(flows, rets):
    rate = flow_signal_hit_rate(flows, rets)
    assert 0.0 <= rate <= 1.0


def test_flows_report_runs(prices):
    report = flows_report(prices)
    assert set(report["mean_daily_flow_usd_m"]) == set(prices.columns)
    assert 0.0 <= report["flow_signal_hit_rate"] <= 1.0
    assert -1.0 <= report["mean_crowding"] <= 1.0
    assert -1.0 <= report["max_crowding"] <= 1.0
    assert 0.0 <= report["crowded_day_share"] <= 1.0
