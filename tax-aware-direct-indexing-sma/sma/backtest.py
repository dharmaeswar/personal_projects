"""Backtest: one year of a tax-aware direct-indexing SMA.

Starts fully invested at benchmark weights, then each month rebalances
back to target weights and each week scans for tax-loss harvests.  Reports
tracking error (annualised standard deviation of active returns),
harvested losses, tax alpha at a stated marginal tax rate, turnover, and
pre-tax / after-tax returns.  Tax rate is an explicit assumption, stated
in the README, not a claim about any real client.
"""

import math
import statistics

from .harvester import Harvester, Rebalancer
from .tax_lots import TaxLotBook
from .universe import (DAYS, benchmark_returns, benchmark_weights,
                       generate_prices)

DEFAULT_TAX_RATE = 0.24  # federal long-term/short-term blended assumption


def run_backtest(seed=42, initial_capital=1_000_000.0,
                 tax_rate=DEFAULT_TAX_RATE, loss_threshold=0.07):
    prices = generate_prices(seed=seed)
    weights = benchmark_weights()
    book = TaxLotBook(cash=initial_capital)
    for ticker, w in weights.items():
        book.buy(ticker, w * initial_capital / prices[ticker][0],
                 prices[ticker][0], day=0)
    harvester = Harvester(book, prices, loss_threshold=loss_threshold,
                          min_loss_dollars=1000.0)
    # 1% drift tolerance: only names that moved materially are traded,
    # which keeps one-way turnover in a realistic band for an SMA.
    rebalancer = Rebalancer(book, prices, tolerance=0.01)

    portfolio_values = [initial_capital]
    for day in range(1, DAYS + 1):
        if day % 21 == 0:  # monthly harvest scan, with the rebalance
            harvester.scan(day)
            rebalancer.rebalance(day)
        portfolio_values.append(rebalancer.portfolio_value(day))

    port_rets = [portfolio_values[d] / portfolio_values[d - 1] - 1.0
                 for d in range(1, DAYS + 1)]
    bench_rets = benchmark_returns(prices)
    active = [p - b for p, b in zip(port_rets, bench_rets)]
    tracking_error = statistics.stdev(active) * math.sqrt(252) \
        if len(active) > 1 else 0.0

    # One-way turnover: (total buys + total sells) / 2, as a share of capital.
    # A harvest is one sell plus one substitute buy, so it contributes its
    # proceeds once to one-way turnover.
    turnover = sum(abs(t["dollars"]) for t in rebalancer.trades) / 2.0
    turnover += sum(h["proceeds"] for h in harvester.harvests)
    pre_tax_return = portfolio_values[-1] / initial_capital - 1.0
    tax_benefit = harvester.book.realized_loss * tax_rate
    after_tax_return = (portfolio_values[-1] + tax_benefit) / initial_capital - 1.0
    tax_alpha = after_tax_return - pre_tax_return

    return {
        "seed": seed,
        "initial_capital": initial_capital,
        "final_value": round(portfolio_values[-1], 2),
        "pre_tax_return": round(pre_tax_return, 4),
        "after_tax_return": round(after_tax_return, 4),
        "tax_alpha": round(tax_alpha, 4),
        "tracking_error": round(tracking_error, 4),
        "realized_loss_harvested": round(book.realized_loss, 2),
        "realized_gain": round(book.realized_gain, 2),
        "wash_sale_disallowed": round(book.wash_sale_disallowed, 2),
        "harvest_count": len(harvester.harvests),
        "rebalance_trade_count": len(rebalancer.trades),
        "one_way_turnover_dollars": round(turnover, 2),
        "turnover_pct_of_capital": round(turnover / initial_capital, 4),
        "harvests": harvester.harvests,
        "rebalance_trades": rebalancer.trades,
    }
