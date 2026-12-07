"""Tests for credit index basis and relative-value signals."""

import pytest

from etf_analytics.credit_basis import (
    IndexConstituent,
    basis_signal,
    basis_table,
    cash_cds_basis_bps,
    dv01_hedge_ratio,
    etf_vs_index_basis_bps,
    index_basis_bps,
    index_spread_bps,
    roll_cost_bps,
)

CONSTITUENTS = [
    IndexConstituent("IG Corp A", 0.40, 80.0, 85.0, 0.0008),
    IndexConstituent("IG Corp B", 0.35, 120.0, 110.0, 0.0006),
    IndexConstituent("IG Corp C", 0.25, 200.0, 215.0, 0.0005),
]


def test_cash_cds_basis():
    assert cash_cds_basis_bps(80.0, 85.0) == 5.0
    assert cash_cds_basis_bps(120.0, 110.0) == -10.0


def test_index_spread_weighted_average():
    # 0.40*80 + 0.35*120 + 0.25*200 = 32 + 42 + 50 = 124
    assert index_spread_bps(CONSTITUENTS) == 124.0


def test_index_spread_rejects_bad_weights():
    bad = [IndexConstituent("X", 0.5, 100.0, 100.0, 0.0005)]
    with pytest.raises(ValueError):
        index_spread_bps(bad)
    with pytest.raises(ValueError):
        index_spread_bps([])


def test_index_basis():
    assert index_basis_bps(CONSTITUENTS, 130.0) == 6.0
    assert index_basis_bps(CONSTITUENTS, 124.0) == 0.0


def test_basis_table_rows():
    rows = basis_table(CONSTITUENTS)
    assert [r["basis_bps"] for r in rows] == [5.0, -10.0, 15.0]
    assert rows[0]["name"] == "IG Corp A"


def test_etf_vs_index_basis():
    assert etf_vs_index_basis_bps(239.68, 6.0) == 233.68


def test_roll_cost():
    # (126 - 120) / 3 months = 2 bps per month
    assert roll_cost_bps(120.0, 126.0, 3) == 2.0
    with pytest.raises(ValueError):
        roll_cost_bps(120.0, 126.0, 0)


def test_dv01_hedge_ratio():
    assert dv01_hedge_ratio(0.0008, 0.0005) == 1.6
    with pytest.raises(ValueError):
        dv01_hedge_ratio(0.0008, 0.0)


def test_basis_signal_bands():
    assert basis_signal(6.0) == "LONG_BASIS"
    assert basis_signal(-6.0) == "SHORT_BASIS"
    assert basis_signal(3.0) == "FLAT"
    assert basis_signal(-3.0) == "FLAT"
    assert basis_signal(5.0) == "FLAT"
