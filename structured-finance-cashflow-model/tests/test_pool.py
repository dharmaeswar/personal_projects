"""Tests for the collateral pool cash-flow generation."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sf_cashflow.pool import (PoolParams, generate_pool_cashflows,
                             cpr_from_psa, smm_from_cpr, mdr_from_cdr,
                             monthly_payment)


def test_level_payment_amortises_fully():
    pmt = monthly_payment(100_000_0, 0.065 / 12, 360)
    assert pmt > 0
    # no prepay / no default: pool must fully amortise over the term
    flows = generate_pool_cashflows(
        PoolParams(balance=1_000_000.0, psa=0.0, cdr=0.0), months=360)
    assert abs(flows[-1]["end_balance"]) < 1.0
    assert len(flows) == 360


def test_psa_ramp_reaches_six_percent():
    assert cpr_from_psa(1, 100.0) < 0.06
    assert abs(cpr_from_psa(30, 100.0) - 0.06) < 1e-9
    assert abs(cpr_from_psa(60, 200.0) - 0.12) < 1e-9


def test_collections_cover_interest_plus_principal():
    flows = generate_pool_cashflows(PoolParams())
    for f in flows[:12]:
        assert f["collections"] >= f["interest"] - 1e-6
        assert f["interest"] > 0
        assert f["scheduled_principal"] >= 0
        assert f["prepayment"] >= 0
        assert f["defaulted"] >= 0


def test_higher_cdr_means_more_loss():
    low = generate_pool_cashflows(PoolParams(cdr=0.01))
    high = generate_pool_cashflows(PoolParams(cdr=0.05))
    loss_low = sum(f["loss"] for f in low)
    loss_high = sum(f["loss"] for f in high)
    assert loss_high > loss_low > 0


def test_higher_psa_means_more_prepayment():
    slow = generate_pool_cashflows(PoolParams(psa=50.0))
    fast = generate_pool_cashflows(PoolParams(psa=300.0))
    assert (sum(f["prepayment"] for f in fast)
            > sum(f["prepayment"] for f in slow))
    assert len(fast) < len(slow)


def test_defaults_plus_recoveries_reconcile():
    flows = generate_pool_cashflows(PoolParams())
    for f in flows:
        assert abs(f["defaulted"] - (f["loss"] + f["recovered"])) < 1e-6


def test_pool_balance_never_negative():
    flows = generate_pool_cashflows(PoolParams(cdr=0.10, psa=300.0))
    for f in flows:
        assert f["end_balance"] >= -1e-6


def test_smm_and_mdr_bounds():
    assert 0.0 < smm_from_cpr(0.06) < 0.06
    assert 0.0 < mdr_from_cdr(0.02) < 0.02
    assert smm_from_cpr(0.0) == 0.0
    assert mdr_from_cdr(0.0) == 0.0
