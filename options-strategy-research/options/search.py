"""Parameter search: find the optimal parameterization of the strategy.

The Strategy Development workflow at the heart of this project is
"enhance, refine, and evolve strategies by searching for the optimal
parameterization". This module does exactly that for the delta-hedged
straddle: it grids over the strategy's parameters — tenor
(``expiry_days``) and hedge frequency (``hedge_every``) — runs the
full backtest study for every combination, and ranks the results by
average Sharpe ratio, then by total P&L. The desk sees which
parameterization the data supports, and how far ahead of the next
best it is, instead of a single hand-picked setting.
"""

from .backtest import run_study, study_summary


def search_parameters(prices, expiries=(30, 60), hedge_intervals=(1, 3, 5),
                      rate=0.05, vol=0.25, cost_per_trade=0.02, step=30):
    """Grid-search the straddle parameterization over the price path.

    Returns a list of per-combination dicts, ranked best first
    (highest average Sharpe, then highest total P&L). Each entry
    carries ``expiry_days`` and ``hedge_every`` plus the study
    summary (trades, wins, total P&L, avg Sharpe, worst drawdown).
    """
    if not expiries or not hedge_intervals:
        raise ValueError("expiries and hedge_intervals must be non-empty")
    ranked = []
    for expiry_days in expiries:
        for hedge_every in hedge_intervals:
            results = run_study(prices, expiry_days=expiry_days,
                                rate=rate, vol=vol,
                                cost_per_trade=cost_per_trade,
                                step=step, hedge_every=hedge_every)
            summary = study_summary(results)
            ranked.append({
                "expiry_days": expiry_days,
                "hedge_every": hedge_every,
                "trades": summary["trades"],
                "wins": summary["wins"],
                "total_pnl": summary["total_pnl"],
                "avg_sharpe": summary["avg_sharpe"],
                "worst_drawdown": summary["worst_drawdown"],
            })
    ranked.sort(key=lambda r: (r["avg_sharpe"], r["total_pnl"]),
                reverse=True)
    return ranked


def best_parameters(ranked):
    """The top-ranked parameterization from ``search_parameters``."""
    if not ranked:
        raise ValueError("no search results to rank")
    return ranked[0]
