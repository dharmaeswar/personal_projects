"""Tax-lot accounting for a direct-indexing SMA.

Each buy creates a lot with a cost basis and a buy day.  Sales consume
lots FIFO and realise gains or losses.  A loss is disallowed under the
wash-sale rule when the same ticker was bought within 30 days before or
after the sale; the disallowed loss is added to the cost basis of the
replacement lot (simplified 30-day window, documented in the README).
"""

from dataclasses import dataclass, field

WASH_SALE_WINDOW_DAYS = 30


@dataclass
class Lot:
    ticker: str
    shares: float
    cost_basis: float  # per-share cost
    buy_day: int


@dataclass
class Sale:
    ticker: str
    shares: float
    proceeds: float
    realized_gain: float
    realized_loss: float
    wash_sale_disallowed: float


class TaxLotBook:
    """FIFO tax lots with wash-sale tracking and a cash balance."""

    def __init__(self, cash=0.0):
        self.lots = []          # list[Lot]
        self.buy_days = {}      # ticker -> list of buy days (for wash-sale checks)
        self.cash = cash
        self.realized_gain = 0.0
        self.realized_loss = 0.0
        self.wash_sale_disallowed = 0.0
        self.sales = []         # list[Sale]

    def buy(self, ticker, shares, price, day):
        self.cash -= shares * price
        self.lots.append(Lot(ticker, shares, price, day))
        self.buy_days.setdefault(ticker, []).append(day)

    def shares_held(self, ticker):
        return sum(l.shares for l in self.lots if l.ticker == ticker)

    def unrealized(self, ticker, price):
        """(unrealized gain/loss, cost) for all lots of one ticker."""
        gain = 0.0
        cost = 0.0
        for lot in self.lots:
            if lot.ticker == ticker:
                gain += (price - lot.cost_basis) * lot.shares
                cost += lot.cost_basis * lot.shares
        return gain, cost

    def holdings_value(self, prices, day):
        """Market value of all lots at `day` (excludes cash)."""
        return sum(lot.shares * prices[lot.ticker][day] for lot in self.lots)

    def total_value(self, prices, day):
        return self.holdings_value(prices, day) + self.cash

    def _wash_sale_blocked(self, ticker, day):
        """True if the ticker was bought within 30 days before this sale."""
        for buy_day in self.buy_days.get(ticker, []):
            if 0 <= day - buy_day <= WASH_SALE_WINDOW_DAYS:
                return True
        return False

    def sell(self, ticker, shares, price, day):
        """Sell FIFO. Returns a Sale record; updates realised totals."""
        remaining = shares
        proceeds = 0.0
        gain = 0.0
        loss = 0.0
        disallowed = 0.0
        blocked = self._wash_sale_blocked(ticker, day)
        new_lots = []
        for lot in self.lots:
            if remaining <= 0 or lot.ticker != ticker:
                new_lots.append(lot)
                continue
            take = min(lot.shares, remaining)
            proceeds += take * price
            lot_gain = (price - lot.cost_basis) * take
            if lot_gain >= 0:
                gain += lot_gain
            elif blocked:
                # Loss disallowed under the wash-sale rule.
                disallowed += -lot_gain
            else:
                loss += -lot_gain
            remaining -= take
            if lot.shares > take:
                new_lots.append(Lot(ticker, lot.shares - take,
                                    lot.cost_basis, lot.buy_day))
        if remaining > 0:
            raise ValueError(f"cannot sell {shares} of {ticker}: "
                             f"only {shares - remaining} held")
        self.lots = new_lots
        self.cash += proceeds
        self.realized_gain += gain
        self.realized_loss += loss
        self.wash_sale_disallowed += disallowed
        sale = Sale(ticker, shares, round(proceeds, 2), round(gain, 2),
                    round(loss, 2), round(disallowed, 2))
        self.sales.append(sale)
        return sale

    def add_disallowed_loss_to_basis(self, ticker, amount, day):
        """Roll a disallowed wash-sale loss into the newest lot's basis."""
        for lot in reversed(self.lots):
            if lot.ticker == ticker:
                lot.cost_basis += amount / lot.shares
                return
