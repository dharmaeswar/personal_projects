"""Statistical-rigor validation for systematic equity research.

Added Dec 10, 2026 for an AQR Capital Management Quantitative
Researcher (Global Stock Selection) application. The JD asks for
validating research results with statistical and analytical rigor,
high-quality data onboarding, and production-standard research
infrastructure. ``equity_alpha.py`` builds signals and measures IC;
this module is the independent check on whether a signal's evidence
survives honest scrutiny:

- ``data_quality_report`` — onboarding gates for a price/characteristic
  panel: missing cells, stale (unchanged) prices, non-positive prices,
  and extreme daily moves, each counted, never silently cleaned.
- ``winsorize_cross_section`` — clip each day's cross-section to
  quantile bounds so a handful of outliers cannot drive a regression.
- ``fama_macbeth`` — daily cross-sectional OLS of next-day returns on
  signal characteristics (value, quality, momentum), then time-series
  means of the daily coefficients with Newey-West (HAC) standard
  errors, so autocorrelated coefficient series do not overstate
  significance the way a naive t-statistic would.
- ``newey_west_tstat`` — HAC t-statistic for any daily series (e.g. a
  daily IC series) with a Bartlett kernel.
- ``multiple_testing`` — Bonferroni and Benjamini-Hochberg adjusted
  p-values, because a researcher who tries twenty signals and reports
  the best one has not found a 5%-significant signal.
- ``subperiod_stability`` — split-sample coefficient means, so an
  effect that lives in one half of the sample is flagged, not hidden.
- ``research_validation_report`` — one-call summary combining the
  data-quality gates, Fama-MacBeth results, multiple-testing
  adjustment and subperiod stability into a pass/warn verdict.

All data is synthetic and seeded (see ``equity_alpha.py``). Nothing
here uses real market data, claims a live return, or claims any
affiliation with AQR.
"""

import numpy as np
import pandas as pd
from scipy import stats

from .equity_alpha import (
    cross_sectional_momentum,
    generate_equity_alpha_panel,
    quality_signal,
    value_signal,
)


def data_quality_report(prices, extreme_move=0.25):
    """Count data defects in a price panel; report, never repair.

    Returns counts of missing cells, non-positive prices, stale
    cells (price identical to the previous day, a classic vendor
    carry-forward defect) and extreme daily moves beyond
    ``extreme_move``, plus the share of cells affected and a verdict:
    ``pass`` when no defect class is present, ``warn`` otherwise.
    """
    if prices.empty:
        raise ValueError("prices panel is empty")
    missing = int(prices.isna().sum().sum())
    non_positive = int((prices <= 0).sum().sum())
    stale = int((prices.diff() == 0).sum().sum())
    daily = prices.pct_change()
    extreme = int((daily.abs() > extreme_move).sum().sum())
    total = int(prices.size)
    defects = missing + non_positive + stale + extreme
    return {
        "n_days": int(len(prices)),
        "n_stocks": int(prices.shape[1]),
        "missing_cells": missing,
        "non_positive_cells": non_positive,
        "stale_cells": stale,
        "extreme_move_cells": extreme,
        "defect_share": defects / total if total else float("nan"),
        "verdict": "pass" if defects == 0 else "warn",
    }


def winsorize_cross_section(frame, lower=0.01, upper=0.99):
    """Clip each row (day) to its cross-sectional quantile bounds."""
    if not 0.0 <= lower < upper <= 1.0:
        raise ValueError("require 0 <= lower < upper <= 1")
    lo = frame.quantile(lower, axis=1)
    hi = frame.quantile(upper, axis=1)
    return frame.clip(lower=lo, upper=hi, axis=0)


def newey_west_tstat(series, lags=None):
    """HAC (Newey-West, Bartlett kernel) t-statistic for a mean.

    ``lags`` defaults to the usual floor(4 * (n/100)^(2/9)) rule.
    Returns dict with mean, HAC standard error, t-statistic, two-sided
    p-value and n. With ``lags=0`` this reduces to the naive
    (heteroskedasticity-consistent at lag 0) standard error.
    """
    x = np.asarray([v for v in series if pd.notna(v)], dtype=float)
    n = len(x)
    if n < 3:
        raise ValueError("need at least 3 observations")
    if lags is None:
        lags = int(np.floor(4.0 * (n / 100.0) ** (2.0 / 9.0)))
    lags = max(0, min(int(lags), n - 1))
    mean = float(x.mean())
    resid = x - mean
    long_run_var = float(resid @ resid) / n
    for lag in range(1, lags + 1):
        weight = 1.0 - lag / (lags + 1.0)
        cov = float(resid[lag:] @ resid[:-lag]) / n
        long_run_var += 2.0 * weight * cov
    se = float(np.sqrt(max(long_run_var, 0.0) / n))
    t_stat = mean / se if se > 0 else float("nan")
    p_value = float(2.0 * stats.t.sf(abs(t_stat), df=n - 1)) if se > 0 else float("nan")
    return {"mean": mean, "se": se, "t_stat": float(t_stat),
            "p_value": p_value, "n": n, "lags": lags}


def _daily_cross_sectional_ols(signals, forward_returns):
    """OLS of forward returns on signals, one regression per day.

    ``signals`` maps name -> DataFrame (days x stocks). Returns a
    DataFrame of daily coefficients (intercept first) indexed by day.
    Days with fewer stocks than parameters + 5 are skipped.
    """
    names = list(signals)
    rows = {}
    for day in forward_returns.index:
        y = forward_returns.loc[day]
        cols = [signals[name].loc[day] for name in names]
        frame = pd.concat([y] + cols, axis=1).dropna()
        if len(frame) < len(names) + 6:
            continue
        # Skip warm-up days where a signal has no cross-sectional
        # variation (e.g. momentum before its lookback fills): the
        # coefficient is unidentified there, not zero.
        if any(frame.iloc[:, 1 + i].std() == 0 for i in range(len(names))):
            continue
        design = np.column_stack([np.ones(len(frame)), frame.iloc[:, 1:].to_numpy()])
        coef, *_ = np.linalg.lstsq(design, frame.iloc[:, 0].to_numpy(), rcond=None)
        rows[day] = coef
    return pd.DataFrame.from_dict(rows, orient="index",
                                  columns=["intercept"] + names)


def fama_macbeth(signals, forward_returns):
    """Fama-MacBeth two-pass estimates with Newey-West inference.

    Pass 1: daily cross-sectional OLS. Pass 2: time-series mean of
    each coefficient with HAC standard error, t-statistic and
    p-value. Returns ``{name: {coef, se, t_stat, p_value, n_days}}``
    plus the daily coefficient frame under ``"_daily"``.
    """
    daily = _daily_cross_sectional_ols(signals, forward_returns)
    if len(daily) < 10:
        raise ValueError("too few usable days for Fama-MacBeth")
    out = {}
    for name in daily.columns:
        stats_nw = newey_west_tstat(daily[name].to_numpy())
        out[name] = {"coef": stats_nw["mean"], "se": stats_nw["se"],
                     "t_stat": stats_nw["t_stat"],
                     "p_value": stats_nw["p_value"],
                     "n_days": stats_nw["n"]}
    out["_daily"] = daily
    return out


def multiple_testing(p_values, alpha=0.05):
    """Bonferroni and Benjamini-Hochberg adjusted p-values.

    ``p_values`` maps name -> raw p-value. Returns per-name raw,
    Bonferroni and BH-adjusted p-values with significance flags at
    ``alpha`` under each rule, so signal-mining is priced in.
    """
    names = list(p_values)
    m = len(names)
    if m == 0:
        raise ValueError("no p-values supplied")
    raw = np.array([p_values[n] for n in names], dtype=float)
    if np.any((raw < 0) | (raw > 1)):
        raise ValueError("p-values must lie in [0, 1]")
    bonf = np.minimum(raw * m, 1.0)
    order = np.argsort(raw)
    bh_sorted = raw[order] * m / (np.arange(m) + 1)
    bh_sorted = np.minimum.accumulate(bh_sorted[::-1])[::-1]
    bh = np.empty(m)
    bh[order] = np.minimum(bh_sorted, 1.0)
    return {
        name: {"raw_p": float(raw[i]), "bonferroni_p": float(bonf[i]),
               "bh_p": float(bh[i]),
               "significant_bonferroni": bool(bonf[i] < alpha),
               "significant_bh": bool(bh[i] < alpha)}
        for i, name in enumerate(names)
    }


def subperiod_stability(daily_coefficients, n_periods=2):
    """Mean coefficient per subperiod; flags sign flips across halves."""
    if n_periods < 2:
        raise ValueError("n_periods must be at least 2")
    bounds = np.linspace(0, len(daily_coefficients), n_periods + 1).astype(int)
    chunks = [daily_coefficients.iloc[bounds[i]:bounds[i + 1]]
              for i in range(n_periods)]
    out = {}
    for name in daily_coefficients.columns:
        means = [float(chunk[name].mean()) for chunk in chunks]
        signs = [np.sign(v) for v in means if v != 0]
        out[name] = {"subperiod_means": means,
                     "sign_consistent": len(set(signs)) <= 1}
    return out


def research_validation_report(seed=7):
    """One-call validation of value/quality/momentum on the seeded panel.

    Builds point-in-time signals (momentum skips the most recent
    month; value/quality characteristics are known at formation),
    regresses next-day returns on them Fama-MacBeth style, adjusts
    for multiple testing across the three signals, checks subperiod
    stability and runs the data-quality gates. Verdict is ``pass``
    only if the data gates pass, at least one signal survives BH
    adjustment, and every BH-significant signal is sign-consistent
    across halves; otherwise ``warn`` with the reasons listed.
    """
    prices, characteristics = generate_equity_alpha_panel(seed=seed)
    returns = prices.pct_change()
    forward = returns.shift(-1)
    momentum = cross_sectional_momentum(prices)
    # Broadcast the static characteristics across the price index.
    value = pd.DataFrame(np.tile(value_signal(characteristics).to_numpy(),
                                 (len(prices), 1)),
                         index=prices.index, columns=prices.columns)
    quality = pd.DataFrame(np.tile(quality_signal(characteristics).to_numpy(),
                                   (len(prices), 1)),
                           index=prices.index, columns=prices.columns)
    signals = {"value": value, "quality": quality, "momentum": momentum}
    fm = fama_macbeth(signals, forward)
    daily = fm.pop("_daily")
    adjusted = multiple_testing({k: fm[k]["p_value"] for k in signals})
    stability = subperiod_stability(daily.drop(columns=["intercept"]))
    quality_report = data_quality_report(prices)

    reasons = []
    if quality_report["verdict"] != "pass":
        reasons.append("data-quality defects present")
    survivors = [k for k in signals if adjusted[k]["significant_bh"]]
    if not survivors:
        reasons.append("no signal survives Benjamini-Hochberg adjustment")
    for name in survivors:
        if not stability[name]["sign_consistent"]:
            reasons.append(f"{name} flips sign across subperiods")
    return {
        "data_quality": quality_report,
        "fama_macbeth": {k: {kk: (round(vv, 6) if isinstance(vv, float) else vv)
                             for kk, vv in fm[k].items()} for k in fm},
        "multiple_testing": adjusted,
        "subperiod_stability": stability,
        "bh_survivors": survivors,
        "verdict": "pass" if not reasons else "warn",
        "verdict_reasons": reasons,
    }
