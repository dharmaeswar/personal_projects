"""In-memory brokerage: accounts, positions, reference prices, order fills.

All data is synthetic and seeded deterministically. No real market data,
orders, or accounts are used. An order fills immediately at the reference
price when the account can afford it; fills are booked back into cash and
positions so later guardrails see the real state.
"""

from dataclasses import dataclass, field


@dataclass
class Order:
    order_id: str
    account_id: str
    symbol: str
    side: str  # BUY or SELL
    qty: int
    limit_price: float
    status: str = "NEW"
    fill_price: float = 0.0
    idempotency_key: str = ""
    notional: float = field(init=False)

    def __post_init__(self):
        self.notional = round(self.qty * self.limit_price, 2)


class Brokerage:
    """A tiny deterministic brokerage used only to give the guardrails
    something real to protect."""

    def __init__(self, accounts, reference_prices):
        # accounts: {account_id: {"cash": float, "positions": {symbol: qty}}}
        self.accounts = {
            acc: {"cash": float(v["cash"]),
                  "positions": dict(v.get("positions", {}))}
            for acc, v in accounts.items()
        }
        self.reference_prices = dict(reference_prices)
        self.orders = []
        self._next_id = 1

    def reference_price(self, symbol):
        return self.reference_prices.get(symbol)

    def position(self, account_id, symbol):
        return self.accounts[account_id]["positions"].get(symbol, 0)

    def cash(self, account_id):
        return self.accounts[account_id]["cash"]

    def place(self, account_id, symbol, side, qty, limit_price,
              idempotency_key=""):
        """Validate funds/position, then fill at the reference price.

        Returns (order, error). error is None on success.
        """
        if account_id not in self.accounts:
            return None, "unknown account"
        if symbol not in self.reference_prices:
            return None, "unknown symbol"
        if side not in ("BUY", "SELL"):
            return None, "side must be BUY or SELL"
        if qty <= 0 or limit_price <= 0:
            return None, "qty and limit_price must be positive"
        ref = self.reference_prices[symbol]
        if side == "BUY" and limit_price < ref * 0.95:
            return None, "limit price too far below reference price"
        if side == "SELL" and limit_price > ref * 1.05:
            return None, "limit price too far above reference price"
        cost = qty * ref
        if side == "BUY" and cost > self.accounts[account_id]["cash"]:
            return None, "insufficient cash"
        if side == "SELL" and qty > self.position(account_id, symbol):
            return None, "insufficient position"

        order = Order(
            order_id=f"ORD-{self._next_id:06d}",
            account_id=account_id,
            symbol=symbol,
            side=side,
            qty=qty,
            limit_price=limit_price,
            status="FILLED",
            fill_price=ref,
            idempotency_key=idempotency_key,
        )
        self._next_id += 1
        acc = self.accounts[account_id]
        if side == "BUY":
            acc["cash"] = round(acc["cash"] - cost, 2)
            acc["positions"][symbol] = acc["positions"].get(symbol, 0) + qty
        else:
            acc["cash"] = round(acc["cash"] + cost, 2)
            acc["positions"][symbol] = acc["positions"].get(symbol, 0) - qty
        self.orders.append(order)
        return order, None

    def cancel(self, account_id, order_id):
        for order in self.orders:
            if order.order_id == order_id and order.account_id == account_id:
                if order.status == "FILLED":
                    return None, "filled orders cannot be cancelled"
                order.status = "CANCELLED"
                return order, None
        return None, "order not found"
