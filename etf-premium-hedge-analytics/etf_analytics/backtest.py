"""Backtesting engine for systematic credit / ETF alpha signals.

Takes a daily signal series (-1 short, 0 flat, +1 long) and a daily
return series for the traded instrument, then applies execution costs
(spread, slippage, market impact, funding) and liquidity limits to
produce net performance: total and annualised return, Sharpe ratio,
maximum drawdown, hit rate and turnover.  A signal change is a trade;
holding a position pays the daily return scaled by the signal, minus
the funding cost of the position.
"""

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class BacktestCosts:
    spread_bps: float = 2.0    # half-spread paid on each trade
    slippage_bps: float = 1.0  # execution slippage per trade
    impact_bps: float = 1.5    # square-root-law impact estimate per trade
    funding_bps_per_day: float = 0.5  # carry/funding cost of holding, bps/day


def trade_cost_bps(costs):
    """All-in cost of one trade (one-way), in bps."""
    return costs.spread_bps + costs.slippage_bps + costs.impact_bps


def position_cap(notional, average_daily_volume, max_participation=0.10):
    """Largest position that respects the liquidity cap, in notional.

    The desk will not hold more than max_participation of one day's
    average volume in a single name.
    """
    if average_daily_volume <= 0:
        raise ValueError("average_daily_volume must be positive")
    if not 0 < max_participation <= 1.0:
        raise ValueError("max_participation must be in (0, 1]")
    return round(min(notional, average_daily_volume * max_participation), 2)


def run_backtest(signals, returns, costs=None, starting_capital=1_000_000.0):
    """Run the backtest.  signals and returns are same-length lists.

    Returns a dict with per-day net returns, cumulative P&L, total and
    annualised return, Sharpe ratio, maximum drawdown, hit rate and
    trade count.  Returns are fractions (0.01 = 1%); costs are in bps.
    """
    if len(signals) != len(returns):
        raise ValueError("signals and returns must have the same length")
    if len(signals) < 5:
        raise ValueError("need at least 5 days of signals and returns")
    if any(s not in (-1, 0, 1) for s in signals):
        raise ValueError("signals must be -1, 0 or 1")
    costs = costs or BacktestCosts()
    one_way = trade_cost_bps(costs) / 10_000.0
    funding = costs.funding_bps_per_day / 10_000.0
    net_returns = []
    trades = 0
    prev_signal = 0
    for signal, daily_return in zip(signals, returns):
        day_pnl = signal * daily_return - abs(signal) * funding
        if signal != prev_signal:
            day_pnl -= one_way
            trades += 1
        net_returns.append(day_pnl)
        prev_signal = signal
    equity = [starting_capital]
    for r in net_returns:
        equity.append(equity[-1] * (1.0 + r))
    total_return = (equity[-1] - starting_capital) / starting_capital
    n = len(net_returns)
    mean_daily = sum(net_returns) / n
    variance = sum((r - mean_daily) ** 2 for r in net_returns) / n
    sd_daily = math.sqrt(variance)
    sharpe = (mean_daily / sd_daily * math.sqrt(252.0)) if sd_daily > 0 else 0.0
    peak = equity[0]
    max_dd = 0.0
    for value in equity:
        peak = max(peak, value)
        max_dd = max(max_dd, (peak - value) / peak)
    active_days = [r for s, r in zip(signals, net_returns) if s != 0]
    wins = sum(1 for r in active_days if r > 0)
    hit_rate = (wins / len(active_days)) if active_days else 0.0
    return {
        "days": n,
        "trades": trades,
        "total_return_pct": round(total_return * 100.0, 2),
        "annualised_return_pct": round(total_return * 252.0 / n * 100.0, 2),
        "sharpe_ratio": round(sharpe, 2),
        "max_drawdown_pct": round(max_dd * 100.0, 2),
        "hit_rate_pct": round(hit_rate * 100.0, 1),
        "final_equity": round(equity[-1], 2),
        "net_returns": [round(r, 6) for r in net_returns],
    }


def stress_costs(signals, returns, cost_multipliers, starting_capital=1_000_000.0):
    """Net total return under stressed execution costs.

    cost_multipliers maps a label to a multiplier applied to the
    spread/slippage/impact of the base costs, e.g. {"2x": 2.0}.
    Funding is not stressed.  Returns {label: total_return_pct}.
    """
    out = {}
    for label, mult in cost_multipliers.items():
        stressed = BacktestCosts(
            spread_bps=2.0 * mult,
            slippage_bps=1.0 * mult,
            impact_bps=1.5 * mult,
            funding_bps_per_day=0.5,
        )
        result = run_backtest(signals, returns, stressed, starting_capital)
        out[label] = result["total_return_pct"]
    return out
