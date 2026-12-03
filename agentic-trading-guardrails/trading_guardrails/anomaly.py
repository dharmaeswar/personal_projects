"""Duplicate and anomaly detection over the order stream.

Flags, in plain words, the patterns the JD names: duplicate orders, bursts
of orders in a short window, a size spike against the account's own history,
and a price far from the reference price. Detection is deterministic: it
runs on a step counter the service advances, never on wall-clock time.
"""

from statistics import median


def detect(order, history, reference_price, step, window=10, burst_limit=5):
    """Return a list of anomaly reasons (empty = nothing suspicious).

    history: list of earlier Order objects for the same account, newest last.
    """
    reasons = []
    if reference_price is None:
        return ["unknown symbol"]

    # Duplicate: identical account/symbol/side/qty/price already placed.
    for past in history:
        if (
            past.symbol == order.symbol
            and past.side == order.side
            and past.qty == order.qty
            and past.limit_price == order.limit_price
        ):
            reasons.append(
                f"duplicate of {past.order_id}: same symbol, side, qty "
                f"and price already placed"
            )
            break

    # Price far from reference: more than 5% away.
    drift = abs(order.limit_price - reference_price) / reference_price
    if drift > 0.05:
        reasons.append(
            f"limit price ${order.limit_price:,.2f} is {drift:.1%} away "
            f"from reference ${reference_price:,.2f}"
        )

    # Size spike: qty more than 3x the account's median qty for the symbol.
    same_symbol = [o.qty for o in history if o.symbol == order.symbol]
    if same_symbol:
        med = median(same_symbol)
        if med > 0 and order.qty > 3 * med:
            reasons.append(
                f"qty {order.qty} is more than 3x the account's median "
                f"qty {med:g} for {order.symbol}"
            )
    elif order.qty >= 1_000:
        reasons.append(
            f"qty {order.qty} with no prior history for {order.symbol}"
        )

    # Burst: too many orders in the recent step window. Orders carry the
    # step they were placed on (set by the service); unplaced drafts count
    # as step 0 and fall out of any recent window.
    recent = [o for o in history if getattr(o, "step", 0) > step - window]
    if len(recent) >= burst_limit:
        reasons.append(
            f"burst: {len(recent) + 1} orders in the last {window} steps"
        )
    return reasons
