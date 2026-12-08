"""Tax-loss harvester and rules-based rebalancer.

Harvester: scans every tax lot for an unrealised loss at or beyond a
loss threshold; sells the losing lot and buys the highest-correlated
same-sector substitute (seeded return correlation) so benchmark exposure
is kept, unless a wash-sale block applies.

Rebalancer: compares current portfolio weights with benchmark target
weights; trades any name whose weight drift exceeds a tolerance, sized to
restore the target weight, and reports the one-way turnover it creates.
"""

from .tax_lots import WASH_SALE_WINDOW_DAYS
from .universe import benchmark_weights, correlation, daily_returns, sector_of


def find_substitute(ticker, prices, held_tickers):
    """Highest-return-correlated same-sector name not already held."""
    sector = sector_of(ticker)
    own = daily_returns(prices, ticker)
    best = None
    best_corr = -2.0
    for other, path in prices.items():
        if other == ticker or other in held_tickers:
            continue
        if sector_of(other) != sector:
            continue
        c = correlation(own, daily_returns(prices, other))
        if c > best_corr:
            best_corr = c
            best = other
    return best, best_corr


class Harvester:
    """Loss-threshold harvester with wash-sale guard and substitution."""

    def __init__(self, book, prices, loss_threshold=0.05,
                 min_loss_dollars=500.0):
        self.book = book
        self.prices = prices
        self.loss_threshold = loss_threshold
        self.min_loss_dollars = min_loss_dollars
        self.harvests = []  # dicts describing each harvest

    def scan(self, day):
        """Harvest every eligible losing lot at `day`. Returns harvest list."""
        done = []
        for lot in list(self.book.lots):
            price = self.prices[lot.ticker][day]
            loss_pct = (lot.cost_basis - price) / lot.cost_basis
            loss_dollars = (lot.cost_basis - price) * lot.shares
            if loss_pct < self.loss_threshold:
                continue
            if loss_dollars < self.min_loss_dollars:
                continue
            if self.book._wash_sale_blocked(lot.ticker, day):
                continue
            held = {l.ticker for l in self.book.lots}
            sub, corr = find_substitute(lot.ticker, self.prices, held)
            sale = self.book.sell(lot.ticker, lot.shares, price, day)
            record = {
                "day": day, "sold": lot.ticker,
                "shares": lot.shares,
                "loss_harvested": round(sale.realized_loss, 2),
                "proceeds": round(sale.proceeds, 2),
                "substitute": sub,
                "substitute_correlation": round(corr, 3) if corr > -2 else None,
            }
            if sub:
                # Replace the exposure with the substitute, funded by the
                # sale proceeds, so the portfolio stays fully invested.
                sub_price = self.prices[sub][day]
                sub_shares = sale.proceeds / sub_price
                self.book.buy(sub, sub_shares, sub_price, day)
            done.append(record)
            self.harvests.append(record)
        return done


class Rebalancer:
    """Drift-tolerance rebalancer back to benchmark target weights."""

    def __init__(self, book, prices, tolerance=0.002):
        self.book = book
        self.prices = prices
        self.tolerance = tolerance
        self.trades = []  # dicts describing each rebalance trade

    def portfolio_value(self, day):
        return self.book.total_value(self.prices, day)

    def weights(self, day):
        value = self.portfolio_value(day)
        w = {}
        for lot in self.book.lots:
            w[lot.ticker] = w.get(lot.ticker, 0.0) + \
                lot.shares * self.prices[lot.ticker][day] / value
        return w

    def _sell_non_target_holdings(self, day):
        """Sell substitute holdings older than the wash-sale window.

        Substitutes are temporary: once 30 days have passed, the position
        is swapped back to the benchmark name at the next rebalance.
        """
        targets = benchmark_weights()
        done = []
        for ticker in {lot.ticker for lot in self.book.lots}:
            if ticker in targets:
                continue
            buy_day = min(lot.buy_day for lot in self.book.lots
                          if lot.ticker == ticker)
            if day - buy_day <= WASH_SALE_WINDOW_DAYS:
                continue
            held = self.book.shares_held(ticker)
            price = self.prices[ticker][day]
            self.book.sell(ticker, held, price, day)
            trade = {"day": day, "ticker": ticker,
                     "shares": round(-held, 4),
                     "dollars": round(-held * price, 2)}
            done.append(trade)
            self.trades.append(trade)
        return done

    def rebalance(self, day, cash=0.0):
        """Trade names outside tolerance back to target. Returns trades."""
        self.book.cash += cash
        done = self._sell_non_target_holdings(day)
        targets = benchmark_weights()
        current = self.weights(day)
        value = self.portfolio_value(day)
        # Sells first, so their proceeds fund the buys.
        planned = []
        for ticker, target in targets.items():
            drift = current.get(ticker, 0.0) - target
            if abs(drift) <= self.tolerance:
                continue
            price = self.prices[ticker][day]
            dollars = -drift * value
            planned.append((ticker, dollars / price, dollars))
        for ticker, shares, dollars in planned:
            if shares >= 0:
                continue
            price = self.prices[ticker][day]
            held = self.book.shares_held(ticker)
            sell_shares = min(-shares, held)
            self.book.sell(ticker, sell_shares, price, day)
            trade = {"day": day, "ticker": ticker,
                     "shares": round(-sell_shares, 4),
                     "dollars": round(-sell_shares * price, 2)}
            done.append(trade)
            self.trades.append(trade)
        for ticker, shares, dollars in planned:
            if shares <= 0:
                continue
            price = self.prices[ticker][day]
            buy_shares = min(shares, self.book.cash / price)
            if buy_shares <= 0:
                continue
            self.book.buy(ticker, buy_shares, price, day)
            trade = {"day": day, "ticker": ticker,
                     "shares": round(buy_shares, 4),
                     "dollars": round(buy_shares * price, 2)}
            done.append(trade)
            self.trades.append(trade)
        return done
