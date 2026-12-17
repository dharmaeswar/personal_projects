"""Tests for the prime-brokerage client risk view (margin/prime.py)."""

from __future__ import annotations

import pytest

from margin.portfolio import build_portfolio
from margin.prime import (
    client_risk_report,
    concentration,
    delta,
    group_exposures,
    leverage_and_call,
    pnl_attribution,
)
from margin.reference import Position


def test_futures_delta_is_one_and_option_deltas_bounded():
    for p in build_portfolio():
        d = delta(p)
        if p.kind == "FUT":
            assert d == 1.0
        elif p.kind == "CALL":
            assert 0.0 < d < 1.0
        else:
            assert -1.0 < d < 0.0


def test_gross_at_least_abs_net_per_group():
    for g in group_exposures(build_portfolio()).values():
        assert g["gross"] >= abs(g["net"]) > 0


def test_concentration_shares_and_hhi_bounds():
    conc = concentration(build_portfolio())
    assert conc["total_gross"] > 0
    assert 0.0 < conc["top_share"] <= 1.0
    assert 0.0 < conc["hhi"] <= 1.0
    assert conc["breach"] == (conc["top_share"] > 0.60)


def test_single_group_book_is_fully_concentrated():
    book = [Position("WTI", "CLF7", "FUT", 10, 75.0, 0, 0, 0.30, 0.04,
                     1000, 5.0, 0.10)]
    conc = concentration(book)
    assert conc["top_share"] == pytest.approx(1.0)
    assert conc["hhi"] == pytest.approx(1.0)
    assert conc["breach"] is True


def test_leverage_and_margin_call():
    out = leverage_and_call(total_gross=2_000_000, equity=250_000,
                            required_margin=300_000)
    assert out["leverage"] == pytest.approx(8.0)
    assert out["margin_call"] == pytest.approx(50_000)
    assert out["excess_equity"] == 0.0
    with pytest.raises(ValueError):
        leverage_and_call(1_000, equity=0, required_margin=100)


def test_pnl_attribution_reconciles_exactly():
    attr = pnl_attribution(build_portfolio(), price_shock=-0.05,
                           vol_shock=0.25)
    parts = attr["price_effect"] + attr["vol_effect"] + attr["residual"]
    assert parts == pytest.approx(attr["total_pnl"], abs=1e-6)
    # Net-long energy book: a 5% price drop loses money on price effect.
    assert attr["price_effect"] < 0


def test_client_risk_report_shape():
    report = client_risk_report(build_portfolio(), equity=250_000,
                                required_margin=183_876.14)
    assert set(report) == {"exposures", "concentration", "leverage",
                           "pnl_attribution"}
    assert report["leverage"]["margin_call"] == 0.0
    assert report["leverage"]["excess_equity"] > 0
