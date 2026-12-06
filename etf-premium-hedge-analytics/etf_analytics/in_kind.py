"""In-kind order negotiation, capture, rebalance and order monitoring.

An ETF desk receives creation/redemption orders as baskets of bonds.
For an in-kind order the desk negotiates each basket line with a broker:
the broker offers a par amount at a quoted price, and the desk accepts
(CAPTURED), asks to re-price (RENEGOTIATE) or walks away (REJECTED).
Once the basket is agreed, a rebalance turns the current holdings into
the target basket with the smallest number of trades, and the monitor
watches every order from placement to fill, flagging anything stale or
outside its price tolerance.

All data is synthetic and seeded in the demo.  Nothing here is a claim
about any real broker, price or position.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class InKindLine:
    name: str
    target_par: float        # par the desk wants for this bond
    broker_par: float        # par the broker offers
    broker_price: float      # broker's quoted clean price per 100 par
    reference_price: float   # desk's reference clean price per 100 par
    min_fill: float = 0.90   # accept only if broker covers this share


def price_deviation_bps(line):
    """Broker quote vs reference price, in basis points."""
    if line.reference_price <= 0:
        raise ValueError("reference_price must be positive")
    return (line.broker_price - line.reference_price) / line.reference_price * 10_000.0


def negotiate_line(line, tolerance_bps=25.0):
    """Negotiate one basket line. Returns (status, reason)."""
    if line.target_par <= 0:
        raise ValueError("target_par must be positive")
    if line.broker_par <= 0 or line.broker_price <= 0:
        return "REJECTED", "broker offered nothing usable"
    fill = line.broker_par / line.target_par
    if fill < line.min_fill:
        return "REJECTED", f"broker covers only {fill:.0%} of target par"
    deviation = abs(price_deviation_bps(line))
    if deviation <= tolerance_bps:
        return "CAPTURED", f"price within {tolerance_bps:.0f} bps tolerance"
    if deviation <= 2 * tolerance_bps:
        return "RENEGOTIATE", f"price {deviation:.1f} bps off reference"
    return "REJECTED", f"price {deviation:.1f} bps off reference"


def capture_order(lines, tolerance_bps=25.0):
    """Negotiate every line of an in-kind order and summarise the capture."""
    if not lines:
        raise ValueError("order must have at least one line")
    results = []
    captured_par = 0.0
    target_par = 0.0
    for line in lines:
        status, reason = negotiate_line(line, tolerance_bps)
        results.append({"name": line.name, "status": status, "reason": reason})
        target_par += line.target_par
        if status == "CAPTURED":
            captured_par += min(line.broker_par, line.target_par)
    return {
        "lines": results,
        "captured": sum(1 for r in results if r["status"] == "CAPTURED"),
        "renegotiate": sum(1 for r in results if r["status"] == "RENEGOTIATE"),
        "rejected": sum(1 for r in results if r["status"] == "REJECTED"),
        "fill_rate": round(captured_par / target_par, 4),
    }


@dataclass(frozen=True)
class Trade:
    name: str
    action: str              # BUY or SELL
    par: float               # par to trade
    price: float             # reference clean price per 100 par


def rebalance_trades(current, target_weights, prices, min_trade_par=100_000.0):
    """Trades that move current holdings to the target weights.

    current: {name: par held}.  target_weights: {name: weight 0..1} that
    must sum to 1.  prices: {name: clean price per 100 par}.  A greedy
    pass: each bond trades the difference between its target par and
    what is held, skipping dust below min_trade_par.  No optimisation
    library is used; this is a deterministic greedy rebalance, not a
    Gurobi/CPLEX linear-programming solve.
    """
    if not current:
        raise ValueError("current holdings must not be empty")
    if abs(sum(target_weights.values()) - 1.0) > 1e-9:
        raise ValueError("target weights must sum to 1")
    total_value = sum(par * prices[name] / 100.0
                      for name, par in current.items())
    trades = []
    for name, weight in target_weights.items():
        target_value = total_value * weight
        target_par = target_value / prices[name] * 100.0
        held = current.get(name, 0.0)
        delta = target_par - held
        if abs(delta) < min_trade_par:
            continue
        trades.append(Trade(name, "BUY" if delta > 0 else "SELL",
                            round(abs(delta), 2), prices[name]))
    return trades


def rebalance_turnover(trades, total_par):
    """Traded par as a share of total par (0..1)."""
    if total_par <= 0:
        raise ValueError("total_par must be positive")
    return round(sum(t.par for t in trades) / total_par, 4)


@dataclass
class MonitoredOrder:
    order_id: str
    name: str
    state: str = "PLACED"    # PLACED, PARTIAL, FILLED, CANCELLED
    placed_min: float = 0.0  # minutes since the monitoring window opened
    filled_par: float = 0.0
    target_par: float = 0.0
    last_price: float = 0.0
    reference_price: float = 0.0


class OrderMonitor:
    """Watch orders from placement to fill; flag stale or off-price ones."""

    def __init__(self, stale_after_min=30.0, price_tolerance_bps=25.0):
        self.stale_after_min = stale_after_min
        self.price_tolerance_bps = price_tolerance_bps
        self.orders = {}

    def add(self, order):
        if order.order_id in self.orders:
            raise ValueError(f"duplicate order id {order.order_id}")
        self.orders[order.order_id] = order

    def update(self, order_id, state=None, filled_par=None, last_price=None):
        order = self.orders[order_id]
        if state is not None:
            order.state = state
        if filled_par is not None:
            order.filled_par = filled_par
        if last_price is not None:
            order.last_price = last_price

    def stale_orders(self, now_min):
        """Unfilled orders placed longer ago than the staleness limit."""
        return [o for o in self.orders.values()
                if o.state in ("PLACED", "PARTIAL")
                and now_min - o.placed_min > self.stale_after_min]

    def price_breaches(self):
        """Filled or working orders whose last price is off reference."""
        breaches = []
        for o in self.orders.values():
            if o.reference_price <= 0 or o.last_price <= 0:
                continue
            dev = abs(o.last_price - o.reference_price) / o.reference_price * 10_000.0
            if dev > self.price_tolerance_bps:
                breaches.append((o.order_id, round(dev, 1)))
        return breaches

    def fill_rate(self, order_id):
        """Filled par as a share of target par (0..1)."""
        order = self.orders[order_id]
        if order.target_par <= 0:
            raise ValueError("target_par must be positive")
        return round(min(order.filled_par, order.target_par) / order.target_par, 4)
