"""Two-sided market-making quotes with inventory skew and fill simulation.

Standard-library only. A market maker quotes a bid and an ask around a
theoretical (Black-Scholes) value. This module models the three levers a
quoting engine actually has:

- **Edge**: half the quoted spread, earned when a trade crosses the quote.
- **Inventory skew**: the mid is shifted against the current position, so
  the quote gets more eager to sell what it is long and more eager to buy
  what it is short, scaled by the option's vega (risk per unit of vol).
- **Volatility signal**: a short-horizon signal (e.g. realised minus
  implied vol, in vol points) shifts the mid toward where the desk thinks
  fair value is moving.

Fills are simulated against a stream of incoming market orders: a buy
order lifts the ask, a sell order hits the bid. The book tracks cash,
inventory, capture versus theoretical value (fill price minus theo,
summed over fills), and mark-to-market P&L.
"""

from .pricing import call_price, put_price, greeks


class Quote:
    """One two-sided quote for a single option."""

    __slots__ = ("bid", "ask", "mid", "theo", "skew")

    def __init__(self, bid, ask, mid, theo, skew):
        self.bid = bid
        self.ask = ask
        self.mid = mid
        self.theo = theo
        self.skew = skew

    @property
    def spread(self):
        return self.ask - self.bid


def make_quote(spot, strike, time_to_expiry, rate, vol, kind="call",
               edge=0.05, inventory=0, vega_skew=0.002, signal=0.0,
               tick=0.01):
    """Build a two-sided quote around the Black-Scholes value.

    ``inventory`` is the signed position in contracts (positive = long).
    The mid shifts by ``-inventory * vega * vega_skew`` so a long book
    quotes a lower mid (keener to sell, less keen to buy). ``signal`` is
    in vol points and moves the mid by ``vega * signal``. Prices are
    floored at one tick and rounded to the tick.
    """
    if edge < 0:
        raise ValueError("edge must be non-negative")
    if tick <= 0:
        raise ValueError("tick must be positive")
    price_fn = call_price if kind == "call" else put_price
    theo = price_fn(spot, strike, time_to_expiry, rate, vol)
    g = greeks(spot, strike, time_to_expiry, rate, vol, kind)
    skew = -inventory * g["vega"] * vega_skew + g["vega"] * signal
    mid = theo + skew
    bid = max(tick, round((mid - edge) / tick) * tick)
    ask = round((mid + edge) / tick) * tick
    if ask <= bid:
        ask = bid + tick
    return Quote(bid=round(bid, 10), ask=round(ask, 10),
                 mid=round(mid, 10), theo=theo, skew=round(skew, 10))


class MarketMakerBook:
    """Cash, inventory, and P&L for one quoted option.

    Orders are dicts with ``side`` ("buy" lifts the ask, "sell" hits the
    bid) and ``qty`` (contracts, positive). A fill trades at the current
    quote, then the quote is rebuilt from the new inventory so the next
    order sees the skewed prices.
    """

    def __init__(self, spot, strike, time_to_expiry, rate, vol, kind="call",
                 edge=0.05, vega_skew=0.002, tick=0.01):
        self.spot = spot
        self.strike = strike
        self.time_to_expiry = time_to_expiry
        self.rate = rate
        self.vol = vol
        self.kind = kind
        self.edge = edge
        self.vega_skew = vega_skew
        self.tick = tick
        self.cash = 0.0
        self.inventory = 0
        self.fills = 0
        self.spread_capture = 0.0

    def quote(self, signal=0.0):
        return make_quote(self.spot, self.strike, self.time_to_expiry,
                          self.rate, self.vol, self.kind, edge=self.edge,
                          inventory=self.inventory,
                          vega_skew=self.vega_skew, signal=signal,
                          tick=self.tick)

    def on_order(self, side, qty, signal=0.0):
        """Fill one incoming order against the current quote.

        Returns the fill price. A "buy" order buys from the maker at the
        ask (maker inventory falls); a "sell" order sells to the maker
        at the bid (maker inventory rises).
        """
        if qty <= 0:
            raise ValueError("qty must be positive")
        q = self.quote(signal=signal)
        if side == "buy":
            price = q.ask
            self.inventory -= qty
            self.cash += price * qty
        elif side == "sell":
            price = q.bid
            self.inventory += qty
            self.cash -= price * qty
        else:
            raise ValueError("side must be 'buy' or 'sell'")
        self.fills += 1
        self.spread_capture += abs(price - q.theo) * qty
        return price

    def mark_to_market(self, spot=None, vol=None):
        """Cash plus inventory valued at the current theoretical price."""
        spot = self.spot if spot is None else spot
        vol = self.vol if vol is None else vol
        price_fn = call_price if self.kind == "call" else put_price
        theo = price_fn(spot, self.strike, self.time_to_expiry,
                        self.rate, vol)
        return self.cash + self.inventory * theo
