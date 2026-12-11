"""Loan-modeling framework: funded / unfunded / attrition-runoff / prepayment.

Built for a commercial-bank Quantitative Analyst II - Loan Modeling role:
design and develop PPNR loan-forecasting models for CCAR stress testing and
Business-as-Usual (BAU) forecasting, covering total balance, commitment,
unfunded, funded, attrition/runoff and prepayment components, segmented to
align with business expectations, with fit-for-purpose governance controls.

All data is synthetic and seeded. No real bank, borrower, or regulatory data
is used, and nothing here is a claim about any real institution. Scenario
paths are illustrative, not Federal Reserve scenarios, and the governance
pack is a plain record of purpose/method/limits/controls -- it does not
claim compliance with SR 26-2 or any bank's MRM policy.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

N_QUARTERS = 9

# Illustrative quarterly macro paths (synthetic). BAU = flat benign macro.
SCENARIOS = {
    "bau": {"gdp_growth": [2.0] * 9, "unemployment_rate": [4.5] * 9,
            "ten_year_yield": [4.2] * 9},
    "baseline": {"gdp_growth": [2.0, 2.1, 2.0, 2.2, 2.1, 2.0, 2.0, 2.1, 2.0],
                 "unemployment_rate": [4.5, 4.6, 4.7, 4.7, 4.8, 4.8, 4.9, 4.9, 5.0],
                 "ten_year_yield": [4.2, 4.2, 4.3, 4.3, 4.4, 4.4, 4.4, 4.5, 4.5]},
    "adverse": {"gdp_growth": [0.5, -1.0, -1.5, -0.5, 0.5, 1.0, 1.5, 1.8, 2.0],
                "unemployment_rate": [5.0, 6.0, 7.5, 8.0, 8.0, 7.5, 7.0, 6.5, 6.0],
                "ten_year_yield": [3.5, 3.0, 2.8, 3.0, 3.2, 3.5, 3.8, 4.0, 4.2]},
    "severely_adverse": {
        "gdp_growth": [-2.5, -4.0, -3.0, -1.0, 0.5, 1.0, 1.5, 2.0, 2.0],
        "unemployment_rate": [5.5, 7.0, 9.0, 10.0, 10.5, 10.0, 9.5, 9.0, 8.5],
        "ten_year_yield": [3.0, 2.5, 2.2, 2.5, 2.8, 3.0, 3.3, 3.6, 4.0]},
}


@dataclass(frozen=True)
class Segment:
    """One loan segment's starting stock and behavioural parameters.

    Balances in $ millions. Rates are quarterly fractions of the relevant
    stock. ``drawdown`` converts unfunded commitment to funded balance
    (revolvers draw more in stress); ``attrition`` is runoff/exit of funded
    balance; ``prepayment`` is voluntary early repayment (falls when market
    yields rise above the book rate); ``amortisation`` is scheduled principal.
    """

    name: str
    commitment: float
    funded_share: float
    loan_yield: float          # annual yield on funded balance
    commitment_fee: float      # annual fee on unfunded balance
    base_drawdown: float
    base_attrition: float
    base_prepayment: float
    amortisation: float
    base_origination_rate: float  # new commitments / quarter, share of commitment


SEGMENTS = [
    Segment("C&I", 42000.0, 0.55, 0.068, 0.0035, 0.045, 0.030, 0.008, 0.012, 0.020),
    Segment("CRE", 26000.0, 0.82, 0.062, 0.0025, 0.020, 0.014, 0.006, 0.010, 0.012),
    Segment("Consumer mortgage", 31000.0, 0.97, 0.058, 0.0010, 0.006, 0.010, 0.018, 0.008, 0.016),
    Segment("Auto & other consumer", 12000.0, 0.93, 0.074, 0.0015, 0.010, 0.028, 0.010, 0.030, 0.030),
]


def _clip(x: float, lo: float, hi: float) -> float:
    return min(hi, max(lo, x))


def behavioural_rates(seg: Segment, gdp: float, unemployment: float,
                      ten_year: float) -> dict:
    """Quarterly behavioural rates for one segment under one macro quarter.

    Signs follow the usual priors a validator would check: drawdown rises
    with unemployment (liquidity hoarding), origination rises with GDP and
    falls with unemployment, attrition rises modestly in stress (charge-off
    and exit), prepayment falls as the 10-year yield rises (less refinance
    incentive). All rates are clipped to [0, 0.25].
    """
    stress = unemployment - 4.5
    return {
        "drawdown": _clip(seg.base_drawdown * (1.0 + 0.10 * stress), 0.0, 0.25),
        "attrition": _clip(seg.base_attrition * (1.0 + 0.05 * stress), 0.0, 0.25),
        "prepayment": _clip(
            seg.base_prepayment * math.exp(-0.35 * (ten_year - 4.2)), 0.0, 0.25),
        "origination": _clip(
            seg.base_origination_rate * (1.0 + 0.12 * (gdp - 2.0) - 0.06 * stress),
            0.0, 0.25),
    }


def forecast_segment(seg: Segment, scenario: str, n_quarters: int = N_QUARTERS) -> list[dict]:
    """Forecast one segment; accounting identity commitment = funded+unfunded
    holds every quarter by construction and is re-checked in controls."""
    if scenario not in SCENARIOS:
        raise ValueError(f"unknown scenario: {scenario}")
    macro = SCENARIOS[scenario]
    commitment = seg.commitment
    funded = commitment * seg.funded_share
    rows = []
    for q in range(n_quarters):
        unfunded = commitment - funded
        rates = behavioural_rates(seg, macro["gdp_growth"][q],
                                  macro["unemployment_rate"][q],
                                  macro["ten_year_yield"][q])
        draws = rates["drawdown"] * unfunded
        runoff = rates["attrition"] * funded
        prepay = rates["prepayment"] * funded
        amort = seg.amortisation * funded
        new_commitments = rates["origination"] * commitment
        # New commitments arrive 60% funded (term loans) / 40% unfunded lines.
        funded_next = funded + draws + 0.60 * new_commitments - runoff - prepay - amort
        commitment_next = commitment + new_commitments - runoff - prepay - amort
        funded_next = _clip(funded_next, 0.0, commitment_next)
        avg_funded = 0.5 * (funded + funded_next)
        avg_unfunded = 0.5 * (unfunded + (commitment_next - funded_next))
        interest_income = avg_funded * seg.loan_yield / 4.0
        fee_income = avg_unfunded * seg.commitment_fee / 4.0
        rows.append({
            "segment": seg.name, "quarter": q + 1, "scenario": scenario,
            "commitment": commitment_next, "funded": funded_next,
            "unfunded": commitment_next - funded_next,
            "draws": draws, "attrition_runoff": runoff, "prepayment": prepay,
            "amortisation": amort, "new_commitments": new_commitments,
            "interest_income": interest_income, "fee_income": fee_income,
            "ppnr_contribution": interest_income + fee_income,
            **{f"rate_{k}": v for k, v in rates.items()},
        })
        commitment, funded = commitment_next, funded_next
    return rows


def forecast_portfolio(scenario: str, segments=SEGMENTS) -> dict:
    """Segment forecasts plus portfolio totals per quarter."""
    by_segment = {s.name: forecast_segment(s, scenario) for s in segments}
    totals = []
    for q in range(N_QUARTERS):
        rows = [by_segment[s.name][q] for s in segments]
        totals.append({
            "quarter": q + 1, "scenario": scenario,
            **{k: sum(r[k] for r in rows) for k in
               ("commitment", "funded", "unfunded", "draws", "attrition_runoff",
                "prepayment", "new_commitments", "interest_income",
                "fee_income", "ppnr_contribution")},
        })
    return {"scenario": scenario, "by_segment": by_segment, "totals": totals}


def run_controls(forecasts: dict[str, dict]) -> list[dict]:
    """Governance controls a model owner would run before sign-off.

    Each control returns pass/fail with the measured value, so failures are
    visible rather than silently absorbed.
    """
    controls = []

    def add(name, passed, detail):
        controls.append({"control": name, "passed": bool(passed), "detail": detail})

    worst_identity = 0.0
    min_balance = math.inf
    for fc in forecasts.values():
        for rows in fc["by_segment"].values():
            for r in rows:
                worst_identity = max(worst_identity,
                                     abs(r["commitment"] - r["funded"] - r["unfunded"]))
                min_balance = min(min_balance, r["funded"], r["unfunded"])
    add("commitment = funded + unfunded (all segments/quarters/scenarios)",
        worst_identity < 1e-6, f"max identity error ${worst_identity:.2e}m")
    add("no negative funded or unfunded balances", min_balance >= 0.0,
        f"minimum balance ${min_balance:,.1f}m")

    bau = forecasts["bau"]["totals"][-1]
    sev = forecasts["severely_adverse"]["totals"][-1]
    add("stress origination below BAU (9-quarter total)",
        sum(r["new_commitments"] for r in forecasts["severely_adverse"]["totals"])
        < sum(r["new_commitments"] for r in forecasts["bau"]["totals"]),
        f"severely adverse ${sum(r['new_commitments'] for r in forecasts['severely_adverse']['totals']):,.0f}m"
        f" vs BAU ${sum(r['new_commitments'] for r in forecasts['bau']['totals']):,.0f}m")
    add("stress drawdown rate above BAU in C&I (revolver liquidity draw)",
        forecasts["severely_adverse"]["by_segment"]["C&I"][4]["rate_drawdown"]
        > forecasts["bau"]["by_segment"]["C&I"][4]["rate_drawdown"],
        f"Q5 C&I drawdown rate {forecasts['severely_adverse']['by_segment']['C&I'][4]['rate_drawdown']:.3f}"
        f" vs BAU {forecasts['bau']['by_segment']['C&I'][4]['rate_drawdown']:.3f}")
    add("PPNR contribution positive in every scenario/quarter",
        all(r["ppnr_contribution"] > 0 for fc in forecasts.values() for r in fc["totals"]),
        f"severely adverse Q9 PPNR ${sev['ppnr_contribution']:,.0f}m vs BAU ${bau['ppnr_contribution']:,.0f}m")
    return controls


def backtest_attrition(n_quarters: int = 60, seed: int = 7) -> dict:
    """Out-of-sample backtest of the attrition-rate model vs a naive benchmark.

    Synthetic history: quarterly portfolio attrition rate = 0.020 + 0.0015 x
    (unemployment - 4.5) + noise. OLS on the first 40 quarters, scored on the
    last 20 against predicting the training mean.
    """
    rng = np.random.default_rng(seed)
    unemployment = np.clip(rng.normal(5.5, 1.4, n_quarters), 3.0, 11.0)
    realised = 0.020 + 0.0015 * (unemployment - 4.5) + rng.normal(0.0, 0.0012, n_quarters)
    split = 40
    x_train = np.column_stack([np.ones(split), unemployment[:split] - 4.5])
    coef, *_ = np.linalg.lstsq(x_train, realised[:split], rcond=None)
    x_test = np.column_stack([np.ones(n_quarters - split),
                              unemployment[split:] - 4.5])
    forecast = x_test @ coef
    naive = np.full(n_quarters - split, realised[:split].mean())
    return {
        "intercept": float(coef[0]), "unemployment_coef": float(coef[1]),
        "mae_model": float(np.mean(np.abs(forecast - realised[split:]))),
        "mae_naive": float(np.mean(np.abs(naive - realised[split:]))),
        "n_train": split, "n_test": n_quarters - split,
    }


def governance_pack() -> dict:
    """Fit-for-purpose record: purpose, method, data, limits, controls."""
    forecasts = {name: forecast_portfolio(name) for name in SCENARIOS}
    return {
        "purpose": "PPNR loan-balance forecasting for CCAR-style stress testing "
                   "and BAU planning: funded, unfunded, attrition/runoff and "
                   "prepayment components by segment.",
        "method": "Segment-level stock-flow model; behavioural rates are "
                  "macro-sensitive (drawdown, attrition, prepayment, "
                  "origination) with sign priors checked by controls; "
                  "commitment = funded + unfunded identity enforced.",
        "data": "Synthetic seeded segment stocks and illustrative macro paths; "
                "no real bank, borrower, or regulatory data.",
        "limitations": [
            "Behavioural parameters are illustrative, not estimated on real "
            "loan-level panel data.",
            "No credit-loss, CECL, deposit-beta, or ALM/IRR modelling; PPNR "
            "here is loan interest plus commitment fees only.",
            "Scenario paths are illustrative, not Federal Reserve CCAR "
            "scenarios; no SR 26-2 / MRM compliance is claimed.",
        ],
        "controls": run_controls(forecasts),
        "backtest": backtest_attrition(),
        "q9_totals": {name: fc["totals"][-1] for name, fc in forecasts.items()},
    }


if __name__ == "__main__":
    pack = governance_pack()
    for name, row in pack["q9_totals"].items():
        print(f"{name:18s} Q9 funded ${row['funded']:,.0f}m  "
              f"unfunded ${row['unfunded']:,.0f}m  "
              f"PPNR/qtr ${row['ppnr_contribution']:,.0f}m")
    for c in pack["controls"]:
        print(("PASS " if c["passed"] else "FAIL ") + c["control"] + " -- " + c["detail"])
    bt = pack["backtest"]
    print(f"attrition backtest MAE model {bt['mae_model']:.5f} vs naive {bt['mae_naive']:.5f}")
