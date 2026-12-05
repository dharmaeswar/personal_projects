"""Creation/redemption arbitrage signals for a fixed-income ETF.

An authorized participant creates shares when the ETF trades at a
premium wider than the all-in creation cost, and redeems shares when
it trades at a discount wider than the redemption cost.  The all-in
cost is the creation fee plus the basket's bid/ask spread cost plus
the cost of hedging the basket while it is assembled.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class CreationCosts:
    fee_bps: float = 3.0        # creation/redemption fee
    basket_spread_bps: float = 4.0  # cost of crossing the basket spread
    hedge_cost_bps: float = 2.0     # cost of hedging while assembling


def total_cost_bps(costs):
    return costs.fee_bps + costs.basket_spread_bps + costs.hedge_cost_bps


def arbitrage_signal(premium_bps, costs, buffer_bps=1.0):
    """CREATE when premium beats cost, REDEEM when discount beats cost.

    Returns (signal, edge_bps) where edge is the profit left after
    costs (positive for CREATE, negative magnitude for REDEEM).
    """
    cost = total_cost_bps(costs)
    if premium_bps > cost + buffer_bps:
        return "CREATE", round(premium_bps - cost, 2)
    if premium_bps < -(cost + buffer_bps):
        return "REDEEM", round(-premium_bps - cost, 2)
    return "HOLD", round(premium_bps, 2)


def arbitrage_table(premiums_bps, costs, buffer_bps=1.0):
    """Signal and edge for a list of observed premiums."""
    return [
        {"premium_bps": p, "signal": s, "edge_bps": e}
        for p in premiums_bps
        for s, e in [arbitrage_signal(p, costs, buffer_bps)]
    ]
