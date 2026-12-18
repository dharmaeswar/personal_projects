import pytest

from model_validation_toolkit.equity_valuation import (
    benchmark_equity_book, gap_sensitivity, lifecycle_review)
from model_validation_toolkit.options import black_scholes_price


def contract(prod_factor=1.0, strike=100.0, qty=10, option_type="call"):
    bench = black_scholes_price(100.0, strike, 0.03, 1.0, 0.20, option_type)
    return {"spot": 100.0, "strike": strike, "rate": 0.03,
            "time_to_expiry": 1.0, "vol": 0.20, "option_type": option_type,
            "production_price": bench * prod_factor, "quantity": qty}


def test_clean_book_no_breach_no_reserve():
    out = benchmark_equity_book([contract(), contract(strike=110.0)])
    assert out["breaches"] == 0 and out["model_reserve"] == 0.0


def test_breach_quantifies_reserve():
    out = benchmark_equity_book([contract(prod_factor=1.20, qty=10)])
    assert out["breaches"] == 1 and out["model_reserve"] > 0
    assert out["max_relative_gap"] == pytest.approx(0.20, abs=1e-3)


def test_empty_book_rejected():
    with pytest.raises(ValueError):
        benchmark_equity_book([])


def test_sensitivity_spot_up_call_up():
    out = gap_sensitivity(contract())
    by_shock = {s["shock"]: s["change"] for s in out["scenarios"]}
    assert by_shock["spot +10%"] > 0 > by_shock["spot -10%"]
    assert by_shock["vol +0.05"] > 0
    assert 0 < out["delta"] < 1 and out["vega"] > 0


def test_lifecycle_verdicts():
    clean = [contract(), contract(strike=90.0), contract(strike=110.0),
             contract(strike=120.0)]
    assert lifecycle_review(clean)["verdict"] == "approve"
    one_bad = clean[:3] + [contract(prod_factor=1.3, strike=120.0)]
    out = lifecycle_review(one_bad)
    assert out["verdict"] == "approve_with_restrictions"
    assert out["mitigating_actions"]
    many_bad = [contract(prod_factor=1.3, strike=k)
                for k in (90.0, 100.0, 110.0, 120.0)]
    assert lifecycle_review(many_bad)["verdict"] == "escalate"
