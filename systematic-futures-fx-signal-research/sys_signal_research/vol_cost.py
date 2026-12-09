"""Volatility, dispersion and transaction-cost research.

Covers the Quant Analyst Program themes the rest of the project does
not yet model directly: risk and volatility modeling (EWMA vol
forecasts and their accuracy), the volatility / dispersion quant theme
(cross-sectional dispersion signals), and transaction cost modeling
(spread plus square-root market impact) applied to backtested
strategies. All inputs are the project's synthetic, seeded prices;
nothing here claims a live return.
"""

import numpy as np
import pandas as pd

TRADING_DAYS = 252


def ewma_volatility(returns, halflife=21):
    """EWMA annualised volatility forecast for a return series.

    Uses the RiskMetrics recursion with decay ``lam = 0.5 ** (1 /
    halflife)``. The forecast for day *t* uses only returns up to
    *t - 1*, so there is no look-ahead. Returns a Series of annualised
    vol forecasts aligned with ``returns`` (NaN until the first
    observation).
    """
    lam = 0.5 ** (1.0 / halflife)
    rets = pd.Series(returns, dtype=float)
    var = rets.pow(2).ewm(alpha=1.0 - lam, adjust=False).mean().shift(1)
    return np.sqrt(var) * np.sqrt(TRADING_DAYS)


def vol_forecast_accuracy(returns, halflife=21, window=21):
    """Score an EWMA vol forecast against realised volatility.

    Realised vol is the trailing ``window``-day standard deviation,
    annualised. Returns a dict with the forecast bias (mean forecast
    minus mean realised), the RMSE of the forecast error, and the
    correlation between forecast and realised vol. A good vol model
    has small bias and RMSE and high correlation; the numbers are
    reported so the model's quality is judged, not assumed.
    """
    forecast = ewma_volatility(returns, halflife=halflife)
    realised = (
        pd.Series(returns, dtype=float)
        .rolling(window, min_periods=window)
        .std()
        * np.sqrt(TRADING_DAYS)
    )
    paired = pd.DataFrame({"forecast": forecast, "realised": realised}).dropna()
    error = paired["forecast"] - paired["realised"]
    return {
        "n_days": int(len(paired)),
        "mean_forecast": round(float(paired["forecast"].mean()), 4),
        "mean_realised": round(float(paired["realised"].mean()), 4),
        "bias": round(float(error.mean()), 4),
        "rmse": round(float(np.sqrt((error**2).mean())), 4),
        "correlation": round(float(paired["forecast"].corr(paired["realised"])), 4),
    }


def cross_sectional_dispersion(returns):
    """Daily cross-sectional dispersion of a returns panel.

    Dispersion is the cross-sectional standard deviation of the day's
    returns across instruments — the raw input to a dispersion trade.
    High dispersion days are the ones where single-name moves dominate
    the index move. Returns a Series indexed by the panel's dates.
    """
    panel = pd.DataFrame(returns, dtype=float)
    return panel.std(axis=1)


def dispersion_signal(dispersion, lookback=63):
    """Z-scored dispersion signal, clipped to [-1, 1].

    A positive value means today's dispersion is high versus its own
    trailing history — the dispersion leg is expected to pay — so the
    signal is long dispersion; a negative value is short. The signal
    uses only dispersion values up to the current day.
    """
    disp = pd.Series(dispersion, dtype=float)
    mean = disp.rolling(lookback, min_periods=lookback).mean()
    std = disp.rolling(lookback, min_periods=lookback).std()
    z = (disp - mean) / std.replace(0, np.nan)
    return z.clip(-1.0, 1.0).fillna(0.0)


def dispersion_pnl(dispersion, positions):
    """Toy P&L for a dispersion position on synthetic data.

    The position earns the day-to-day change in dispersion (a long
    dispersion trade gains when dispersion rises). This is a research
    proxy on synthetic prices, not a tradable strategy: it checks
    whether the signal's timing lines up with dispersion moves, and
    nothing more. Positions apply from the next day (no look-ahead).
    """
    disp = pd.Series(dispersion, dtype=float)
    pos = pd.Series(positions, dtype=float).reindex(disp.index).fillna(0.0)
    applied = pos.shift(1).fillna(0.0)
    pnl = applied * disp.diff().fillna(0.0)
    return pd.DataFrame(
        {"pnl": pnl, "position": applied, "dispersion_change": disp.diff().fillna(0.0)}
    )


def transaction_cost_bps(trade_notional, adv, spread_bps, impact_coeff=10.0):
    """Per-trade transaction cost in basis points of notional.

    Cost = half the bid-ask spread + square-root market impact:
    ``impact_bps = impact_coeff * sqrt(trade_notional / adv)`` where
    ``adv`` is the instrument's average daily volume in the same
    units as ``trade_notional``. A trade that is 1% of ADV costs the
    half-spread plus ``impact_coeff`` bps of impact; a trade that is
    0.01% of ADV costs almost only the spread. Zero or negative
    notionals and ADV raise ValueError.
    """
    if trade_notional <= 0:
        raise ValueError("trade_notional must be positive")
    if adv <= 0:
        raise ValueError("adv must be positive")
    if spread_bps < 0:
        raise ValueError("spread_bps cannot be negative")
    participation = trade_notional / adv
    impact_bps = impact_coeff * np.sqrt(participation)
    return float(spread_bps / 2.0 + impact_bps)


def estimate_trade_costs(trades, adv, spread_bps, impact_coeff=10.0):
    """Apply the cost model to a series of trade notionals.

    ``trades`` is a Series of trade notionals (same units as ``adv``).
    Returns a DataFrame with the per-trade cost in bps and in notional
    units, plus the total cost. Useful for turning a backtest's
    turnover into a cost line that respects trade size.
    """
    notionals = pd.Series(trades, dtype=float)
    costs_bps = notionals.apply(
        lambda n: transaction_cost_bps(n, adv, spread_bps, impact_coeff)
    )
    cost_value = notionals * costs_bps / 10_000.0
    return pd.DataFrame(
        {
            "notional": notionals,
            "cost_bps": costs_bps,
            "cost_value": cost_value,
        }
    )


def vol_cost_report(prices, seed=42):
    """One-call summary: vol forecast quality, dispersion, costs.

    Runs on the project's synthetic price panel: EWMA vol-forecast
    accuracy per instrument, the dispersion signal's hit rate on the
    cross-section, and the cost model's bill for a fixed 1%-of-ADV
    daily trade. Returns a plain dict for the research report.
    """
    from .data import daily_returns

    rets = daily_returns(prices)
    vol_accuracy = {
        name: vol_forecast_accuracy(rets[name]) for name in rets.columns
    }
    dispersion = cross_sectional_dispersion(rets)
    signal = dispersion_signal(dispersion)
    pnl = dispersion_pnl(dispersion, signal)
    hit_rate = float((pnl["pnl"] > 0).mean())
    # Cost model: a $1m trade against $100m ADV at a 2bp spread.
    sample_cost = transaction_cost_bps(1_000_000, 100_000_000, 2.0)
    return {
        "vol_forecast_accuracy": vol_accuracy,
        "mean_dispersion": round(float(dispersion.mean()), 4),
        "dispersion_signal_hit_rate": round(hit_rate, 4),
        "dispersion_pnl_total": round(float(pnl["pnl"].sum()), 4),
        "sample_trade_cost_bps": round(sample_cost, 4),
    }
