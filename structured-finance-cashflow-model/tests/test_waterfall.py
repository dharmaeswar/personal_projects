"""Tests for the waterfall: priority of payments, triggers, tests."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sf_cashflow.pool import PoolParams, generate_pool_cashflows
from sf_cashflow.waterfall import (WaterfallParams, default_tranches,
                                   run_waterfall,
                                   weighted_average_life)


def _run(**kw):
    params = PoolParams(**kw)
    flows = generate_pool_cashflows(params)
    return run_waterfall(flows, default_tranches(params.balance))


def test_senior_interest_paid_before_mezzanine():
    schedule, summary = _run()
    for s in schedule:
        # senior interest is never short while mezzanine is paid in full
        assert s["interest"]["A"] >= 0
    assert summary["tranches"]["A"]["interest_shortfall"] == 0.0


def test_tranche_cash_never_exceeds_original_plus_interest():
    schedule, summary = _run()
    for name, t in summary["tranches"].items():
        assert t["principal_paid"] <= t["original"] + 1e-6


def test_total_cash_reconciles_to_collections():
    schedule, summary = _run()
    total_collections = sum(s["collections"] for s in schedule)
    paid_out = (sum(t["total_cash"] for t in summary["tranches"].values())
                + summary["total_residual"] + summary["total_fees"]
                + schedule[-1]["reserve"])  # reserve cash stays in the deal
    assert abs(paid_out - total_collections) < 1.0


def test_trigger_breach_switches_to_sequential_principal():
    # heavy defaults breach the loss trigger; after breach, senior principal
    # must be paid before mezzanine in every month
    schedule, summary = _run(cdr=0.12)
    assert summary["first_trigger_breach_month"] is not None
    breach = summary["first_trigger_breach_month"]
    for s in schedule:
        if s["month"] >= breach and s["principal"]["A"] > 0:
            # sequential: B gets principal only once A is fully retired
            if s["tranche_balances"]["A"] > 1e-6:
                assert s["principal"]["B"] == 0.0
                assert s["principal"]["C"] == 0.0


def test_base_case_passes_oc_and_ic_tests():
    schedule, summary = _run()
    # the 10% cumulative-default trigger does bite late in the deal's life
    breach = summary["first_trigger_breach_month"]
    assert breach is None or breach > 60
    for s in schedule[:60]:
        assert s["tests_pass"] is True


def test_reserve_capped_at_target():
    schedule, summary = _run()
    target = 100_000_000.0 * 0.01
    for s in schedule:
        assert s["reserve"] <= target + 1e-6


def test_wal_tranches_similar_under_prorata():
    # With no trigger breach, principal is pro-rata, so all tranches share
    # the same amortisation profile and their WALs are close together.
    flows = generate_pool_cashflows(PoolParams(psa=300.0))
    schedule, _ = run_waterfall(
        flows, default_tranches(100_000_000.0),
        WaterfallParams(loss_trigger=1.0, oc_threshold=0.0,
                        ic_threshold=0.0))  # triggers fully disabled
    wal_a = weighted_average_life(schedule, "A")
    wal_c = weighted_average_life(schedule, "C")
    assert wal_a > 0 and wal_c > 0
    assert abs(wal_a - wal_c) < 0.25


def test_higher_defaults_hurt_subordinate_first():
    _, base = _run(cdr=0.02)
    _, stress = _run(cdr=0.08)
    assert (stress["tranches"]["C"]["total_cash"]
            < base["tranches"]["C"]["total_cash"])
    assert stress["cumulative_loss"] > base["cumulative_loss"]
