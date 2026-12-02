"""Scenario and sensitivity analysis for the structured-finance cash-flow model.

Named scenarios mirror what a ratings / modelling team runs: a base case,
rate shocks, prepayment speeds, a default stress, and a macro stress in
which higher unemployment lifts the default rate. Sensitivity bumps one
factor at a time off the base case so the effect on each tranche is visible.
"""

from .pool import PoolParams, generate_pool_cashflows
from .waterfall import WaterfallParams, default_tranches, run_waterfall, \
    weighted_average_life

SCENARIOS = {
    "base": {},
    "rates_up_200bp": {"psa": 60.0},        # higher rates slow prepayments
    "rates_down_200bp": {"psa": 250.0},     # lower rates speed prepayments
    "fast_prepay_psa300": {"psa": 300.0},
    "slow_prepay_psa50": {"psa": 50.0},
    "default_stress_cdr5": {"cdr": 0.05},
    "macro_stress": {"cdr": 0.08, "psa": 60.0, "recovery": 0.25},
}


def run_scenario(name, pool_params=None, waterfall_params=None):
    """Run one named scenario; returns (schedule, summary) with WALs."""
    pool_params = pool_params or PoolParams()
    overrides = SCENARIOS[name]
    flows = generate_pool_cashflows(
        pool_params,
        cdr=overrides.get("cdr"),
        psa=overrides.get("psa"),
    )
    if "recovery" in overrides:
        # recovery is a pool-level input: regenerate with the override
        import dataclasses
        pool_params = dataclasses.replace(pool_params,
                                          recovery=overrides["recovery"])
        flows = generate_pool_cashflows(
            pool_params,
            cdr=overrides.get("cdr"),
            psa=overrides.get("psa"),
        )
    schedule, summary = run_waterfall(
        flows, default_tranches(pool_params.balance),
        waterfall_params or WaterfallParams())
    for tname in summary["tranches"]:
        summary["tranches"][tname]["wal_years"] = round(
            weighted_average_life(schedule, tname), 2)
    summary["scenario"] = name
    return schedule, summary


def run_all_scenarios(pool_params=None, waterfall_params=None):
    """Run every named scenario; returns {name: summary}."""
    return {name: run_scenario(name, pool_params, waterfall_params)[1]
            for name in SCENARIOS}


def sensitivity(pool_params=None):
    """One-factor bumps off the base case: CDR, PSA and recovery.

    Returns {bump_label: {tranche: total_cash, ...}} for the C tranche,
    the first-loss piece, plus the cumulative loss for each bump.
    """
    base = PoolParams() if pool_params is None else pool_params
    bumps = {
        "base": {},
        "cdr_+100bp": {"cdr": base.cdr + 0.01},
        "cdr_+300bp": {"cdr": base.cdr + 0.03},
        "psa_200": {"psa": 200.0},
        "psa_50": {"psa": 50.0},
        "recovery_25pct": {"recovery": 0.25},
        "recovery_60pct": {"recovery": 0.60},
    }
    out = {}
    for label, over in bumps.items():
        import dataclasses
        p = dataclasses.replace(base, **over)
        flows = generate_pool_cashflows(p)
        _, summary = run_waterfall(flows, default_tranches(p.balance))
        out[label] = {
            "cumulative_loss": round(summary["cumulative_loss"], 2),
            "tranche_C_cash": round(
                summary["tranches"]["C"]["total_cash"], 2),
            "tranche_A_cash": round(
                summary["tranches"]["A"]["total_cash"], 2),
            "first_breach_month":
                summary["first_trigger_breach_month"],
        }
    return out
