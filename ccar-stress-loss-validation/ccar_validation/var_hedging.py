"""VaR, hedging-effectiveness, and cash-flow model validation.

Extends the CCAR stress-loss validation suite with the market-risk side of
a Risk & Resilience practice: validation of a VaR engine (historic,
parametric, and Monte Carlo), backtesting of VaR forecasts with the Kupiec
proportion-of-failures test, validation of a delta-hedging programme, and
validation of a loan cash-flow projection model.

All data is synthetic and seeded. No real market, trade, or borrower data
is used, and nothing here is a claim about any real price, portfolio, or
risk figure. Option deltas use the Black-Scholes closed form on simulated
paths only; they are not real Greeks calculations.

Covers the McKinsey Senior Analyst, Risk & Resilience (Job 114555)
requirements: VaR (historic, parametric, Monte Carlo), stress testing and
scenario analysis, hedging, cash-flow modeling, and model validation across
equities, rates, credit, FX and commodities.
"""

from __future__ import annotations

import math
from statistics import NormalDist

import numpy as np
import pandas as pd

RNG_SEED = 42
N_DAYS = 500
N_MC_PATHS = 10_000

# Daily volatilities (synthetic, per asset class) and drift.
ASSETS = ["equities", "rates", "credit", "fx", "commodities"]
DAILY_VOL = {
    "equities": 0.012,
    "rates": 0.004,
    "credit": 0.006,
    "fx": 0.007,
    "commodities": 0.016,
}
DAILY_MEAN = {
    "equities": 0.0004,
    "rates": 0.0001,
    "credit": 0.0002,
    "fx": 0.0,
    "commodities": 0.0002,
}
# Mild cross-asset correlation used to build a correlated return sample.
CORR = 0.25


def generate_market_returns(
    n_days: int = N_DAYS, seed: int = RNG_SEED
) -> pd.DataFrame:
    """Seeded synthetic daily returns for five asset classes.

    A single common factor plus idiosyncratic noise gives the returns a
    realistic mild positive cross-asset correlation.
    """
    rng = np.random.default_rng(seed)
    factor = rng.normal(0.0, 1.0, n_days)
    returns = {}
    for asset in ASSETS:
        vol = DAILY_VOL[asset]
        idio = rng.normal(0.0, 1.0, n_days)
        # sqrt(CORR) weight on the common factor keeps the correlation near CORR.
        z = math.sqrt(CORR) * factor + math.sqrt(1.0 - CORR) * idio
        returns[asset] = DAILY_MEAN[asset] + vol * z
    return pd.DataFrame(returns)


def historical_var(returns: np.ndarray, confidence: float = 0.95) -> float:
    """Historical VaR: the (1 - confidence) quantile of the return sample.

    Returned as a positive loss amount (fraction of portfolio value).
    """
    returns = np.asarray(returns, dtype=float)
    return float(-np.quantile(returns, 1.0 - confidence))


def parametric_var(
    returns: np.ndarray, confidence: float = 0.95
) -> float:
    """Parametric (variance-covariance) VaR under a normal assumption."""
    returns = np.asarray(returns, dtype=float)
    z = NormalDist().inv_cdf(confidence)
    return float(-(np.mean(returns) - z * np.std(returns, ddof=1)))


def monte_carlo_var(
    returns: np.ndarray,
    confidence: float = 0.95,
    n_paths: int = N_MC_PATHS,
    seed: int = RNG_SEED,
) -> float:
    """Monte Carlo VaR: simulate returns from the fitted normal and take the tail."""
    returns = np.asarray(returns, dtype=float)
    rng = np.random.default_rng(seed)
    simulated = rng.normal(
        np.mean(returns), np.std(returns, ddof=1), size=n_paths
    )
    return float(-np.quantile(simulated, 1.0 - confidence))


def expected_shortfall(returns: np.ndarray, confidence: float = 0.95) -> float:
    """Expected shortfall: mean loss beyond the historical VaR threshold."""
    returns = np.asarray(returns, dtype=float)
    var = historical_var(returns, confidence)
    tail = returns[returns <= -var]
    if len(tail) == 0:
        return var
    return float(-np.mean(tail))


def kupiec_test(n_breaches: int, n_obs: int, confidence: float = 0.95) -> dict:
    """Kupiec proportion-of-failures test for a VaR model.

    LR = -2 ln[ ((1-p)^(n-x) p^x) / ((1-x/n)^(n-x) (x/n)^x) ], p = 1 - confidence.
    Under the null the statistic is chi-square with 1 degree of freedom,
    whose survival function is erfc(sqrt(LR / 2)).
    """
    p = 1.0 - confidence
    x = int(n_breaches)
    n = int(n_obs)
    if x == 0:
        lr = -2.0 * n * math.log(1.0 - p)
    elif x == n:
        lr = -2.0 * n * math.log(p)
    else:
        lr = -2.0 * (
            (n - x) * math.log(1.0 - p)
            + x * math.log(p)
            - (n - x) * math.log(1.0 - x / n)
            - x * math.log(x / n)
        )
    lr = max(lr, 0.0) + 0.0  # +0.0 normalises -0.0 so reports print 0.00
    p_value = float(math.erfc(math.sqrt(lr / 2.0)))
    return {
        "breaches": x,
        "n_obs": n,
        "expected_breaches": float(n * p),
        "breach_rate": float(x / n),
        "lr_statistic": float(lr),
        "p_value": p_value,
        "passes_5pct": bool(p_value > 0.05),
    }


def backtest_var(
    returns: np.ndarray, var: float, confidence: float = 0.95
) -> dict:
    """Count VaR breaches (return worse than -VaR) and run the Kupiec test."""
    returns = np.asarray(returns, dtype=float)
    breaches = int(np.sum(returns < -var))
    result = kupiec_test(breaches, len(returns), confidence)
    result["var"] = float(var)
    result["confidence"] = float(confidence)
    return result


def black_scholes_call_delta(
    spot: float, strike: float, tau: float, rate: float, vol: float
) -> float:
    """Black-Scholes delta of a European call (tau in years)."""
    if tau <= 0:
        return 1.0 if spot > strike else 0.0
    d1 = (math.log(spot / strike) + (rate + 0.5 * vol**2) * tau) / (
        vol * math.sqrt(tau)
    )
    return float(NormalDist().cdf(d1))


def delta_hedge_effectiveness(
    n_days: int = 252,
    spot0: float = 100.0,
    strike: float = 100.0,
    rate: float = 0.02,
    vol: float = 0.20,
    n_options: int = 100,
    seed: int = RNG_SEED,
) -> dict:
    """Validate a daily-rebalanced delta hedge on a synthetic call position.

    Simulates one GBM path for the underlying, rebalances a delta hedge in
    the underlying each day, and compares the variance of the hedged P&L
    with the unhedged option P&L. Effectiveness = 1 - Var(hedged)/Var(unhedged)
    is computed over a set of independent paths.
    """
    rng = np.random.default_rng(seed)
    dt = 1.0 / 252.0
    n_paths = 200
    hedged_pnl = []
    unhedged_pnl = []
    for _ in range(n_paths):
        shocks = rng.normal(0.0, 1.0, n_days)
        spots = [spot0]
        for shock in shocks:
            spots.append(
                spots[-1]
                * math.exp((rate - 0.5 * vol**2) * dt + vol * math.sqrt(dt) * shock)
            )
        spots = np.array(spots)
        # Option value at inception (Black-Scholes, tau = 1 year).
        tau0 = 1.0
        d1 = (math.log(spot0 / strike) + (rate + 0.5 * vol**2) * tau0) / (
            vol * math.sqrt(tau0)
        )
        d2 = d1 - vol * math.sqrt(tau0)
        call0 = spot0 * NormalDist().cdf(d1) - strike * math.exp(
            -rate * tau0
        ) * NormalDist().cdf(d2)
        # Hedge: hold -delta * n_options shares, rebalanced daily.
        hedge_shares = -black_scholes_call_delta(spot0, strike, tau0, rate, vol) * n_options
        cash = -call0 * n_options - hedge_shares * spot0  # self-financing start
        pnl_path = [0.0]
        for t in range(1, n_days + 1):
            tau = max(tau0 - t * dt, 0.0)
            delta = black_scholes_call_delta(spots[t], strike, tau, rate, vol)
            new_shares = -delta * n_options
            cash -= (new_shares - hedge_shares) * spots[t]
            hedge_shares = new_shares
            # Mark-to-market of the hedged book: option payoff at expiry only
            # approximated here by intrinsic value at the final date is not
            # needed mid-path; track hedge P&L vs unhedged option value move.
            pnl_path.append(cash + hedge_shares * spots[t])
        # Final option payoff and final hedge value. pnl_path[-1] already
        # includes the initial option premium paid (cash starts at
        # -call0*n - hedge_shares*S0), so add only the payoff.
        call_payoff = max(spots[-1] - strike, 0.0)
        hedged = pnl_path[-1] + call_payoff * n_options
        unhedged = (call_payoff - call0) * n_options
        hedged_pnl.append(hedged)
        unhedged_pnl.append(unhedged)
    hedged_pnl = np.array(hedged_pnl)
    unhedged_pnl = np.array(unhedged_pnl)
    var_ratio = float(np.var(hedged_pnl) / np.var(unhedged_pnl)) if np.var(unhedged_pnl) > 0 else 0.0
    return {
        "n_paths": n_paths,
        "hedged_pnl_std": float(np.std(hedged_pnl)),
        "unhedged_pnl_std": float(np.std(unhedged_pnl)),
        "hedge_effectiveness": float(1.0 - var_ratio),
        "hedged_pnl_mean": float(np.mean(hedged_pnl)),
        "unhedged_pnl_mean": float(np.mean(unhedged_pnl)),
    }


def generate_cashflow_pool(
    n_loans: int = 1_000, seed: int = RNG_SEED
) -> pd.DataFrame:
    """Seeded synthetic amortising loan pool with model-projected cash flows.

    Each loan has a balance, a coupon, a term in months, and a model-projected
    monthly cash flow (scheduled principal + interest, adjusted for expected
    prepayment). Realised cash flows add seeded noise and a prepayment shock.
    """
    rng = np.random.default_rng(seed)
    balance = rng.uniform(50_000, 500_000, n_loans)
    coupon = rng.uniform(0.03, 0.08, n_loans)
    term_months = rng.integers(12, 361, n_loans)
    monthly_rate = coupon / 12.0
    # Level-payment amortisation: monthly payment per loan.
    payment = balance * monthly_rate / (1.0 - (1.0 + monthly_rate) ** (-term_months))
    # Model-projected first-year cash flow: 12 payments, haircut for expected prepayment.
    expected_prepay = rng.uniform(0.0, 0.10, n_loans)
    projected = 12.0 * payment * (1.0 - expected_prepay)
    # Realised: same schedule, with prepayment noise and a small random shock.
    realised_prepay = np.clip(expected_prepay + rng.normal(0.0, 0.02, n_loans), 0.0, 0.30)
    realised = 12.0 * payment * (1.0 - realised_prepay) * rng.normal(1.0, 0.01, n_loans)
    return pd.DataFrame(
        {
            "loan_id": np.arange(1, n_loans + 1),
            "balance": np.round(balance, 2),
            "coupon": np.round(coupon, 4),
            "term_months": term_months,
            "projected_cashflow_12m": np.round(projected, 2),
            "realised_cashflow_12m": np.round(realised, 2),
        }
    )


def cashflow_validation(pool: pd.DataFrame) -> dict:
    """Validate the cash-flow projection model against realised cash flows."""
    projected = pool["projected_cashflow_12m"].to_numpy(dtype=float)
    realised = pool["realised_cashflow_12m"].to_numpy(dtype=float)
    errors = projected - realised
    mape = float(np.mean(np.abs(errors) / np.maximum(realised, 1.0)))
    return {
        "n_loans": int(len(pool)),
        "total_projected": float(projected.sum()),
        "total_realised": float(realised.sum()),
        "bias": float(np.mean(errors)),
        "mae": float(np.mean(np.abs(errors))),
        "mape": mape,
        "within_5pct": float(np.mean(np.abs(errors) / np.maximum(realised, 1.0) <= 0.05)),
    }


def build_var_hedging_section(
    market_returns: pd.DataFrame | None = None,
    cashflow_pool: pd.DataFrame | None = None,
) -> str:
    """Run the VaR / hedging / cash-flow validation and render the report section."""
    if market_returns is None:
        market_returns = generate_market_returns()
    if cashflow_pool is None:
        cashflow_pool = generate_cashflow_pool()

    # Equal-weighted portfolio across the five asset classes.
    portfolio_returns = market_returns.mean(axis=1).to_numpy()
    lines = []
    lines.append("14. VAR, HEDGING & CASH-FLOW MODEL VALIDATION (NEW, NOV 2026)")
    lines.append(
        "   VaR engine validation (historic, parametric, Monte Carlo), Kupiec "
        "backtesting, delta-hedging effectiveness, and cash-flow projection "
        "validation on seeded synthetic data."
    )
    lines.append("")
    lines.append("   14.1 VaR BY METHOD (EQUAL-WEIGHTED 5-ASSET PORTFOLIO, 500 DAYS)")
    lines.append("   confidence  historic  parametric  monte_carlo  expected_shortfall")
    var_results = {}
    for conf in (0.95, 0.99):
        hist = historical_var(portfolio_returns, conf)
        para = parametric_var(portfolio_returns, conf)
        mc = monte_carlo_var(portfolio_returns, conf)
        es = expected_shortfall(portfolio_returns, conf)
        var_results[conf] = (hist, para, mc, es)
        lines.append(
            f"   {conf:>10.0%}  {hist:>8.4f}  {para:>10.4f}  {mc:>11.4f}  {es:>18.4f}"
        )
    lines.append("")
    lines.append("   14.2 VAR BACKTEST (KUPIEC PROPORTION-OF-FAILURES TEST)")
    for conf in (0.95, 0.99):
        hist = var_results[conf][0]
        bt = backtest_var(portfolio_returns, hist, conf)
        lines.append(
            f"   {conf:>5.0%} VaR={hist:.4f}: breaches={bt['breaches']} "
            f"(expected {bt['expected_breaches']:.1f}), breach rate "
            f"{bt['breach_rate']:.3f}, Kupiec LR={bt['lr_statistic']:.2f}, "
            f"p={bt['p_value']:.3f} -> "
            f"{'PASS' if bt['passes_5pct'] else 'FAIL'} at 5%"
        )
    lines.append("")
    lines.append("   14.3 DELTA-HEDGING EFFECTIVENESS (200 SIMULATED PATHS)")
    hedge = delta_hedge_effectiveness()
    lines.append(
        f"   Unhedged option P&L std: ${hedge['unhedged_pnl_std']:,.2f}; "
        f"hedged P&L std: ${hedge['hedged_pnl_std']:,.2f}; "
        f"hedge effectiveness: {hedge['hedge_effectiveness']:.3f} "
        f"(1 - Var(hedged)/Var(unhedged))."
    )
    lines.append("")
    lines.append("   14.4 CASH-FLOW PROJECTION VALIDATION (1,000-LOAN POOL, 12M)")
    cf = cashflow_validation(cashflow_pool)
    lines.append(
        f"   Projected 12m cash flow: ${cf['total_projected']:,.2f}; realised: "
        f"${cf['total_realised']:,.2f}; MAE per loan: ${cf['mae']:,.2f}; "
        f"MAPE: {cf['mape']:.3%}; share of loans within 5% of realised: "
        f"{cf['within_5pct']:.3f}."
    )
    lines.append("")
    lines.append("   14.5 VALIDATION CONCLUSION")
    kupiec_pass = all(
        backtest_var(portfolio_returns, var_results[c][0], c)["passes_5pct"]
        for c in (0.95, 0.99)
    )
    lines.append(
        "   VaR backtest "
        + ("passes" if kupiec_pass else "FAILS")
        + " the Kupiec test at 5% for both 95% and 99% confidence."
    )
    lines.append(
        f"   Delta hedging removes {hedge['hedge_effectiveness']:.1%} of the "
        "option P&L variance on simulated paths (daily rebalancing)."
    )
    lines.append(
        f"   Cash-flow model MAPE is {cf['mape']:.2%}; "
        f"{cf['within_5pct']:.0%} of loans project within 5% of realised cash flow."
    )
    return "\n".join(lines) + "\n"
