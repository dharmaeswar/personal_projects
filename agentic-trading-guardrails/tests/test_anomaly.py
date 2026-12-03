from trading_guardrails.anomaly import detect
from trading_guardrails.orders import Order


def _order(order_id="ORD-000001", symbol="AAPL", side="BUY", qty=10,
           price=200.0, step=1):
    order = Order(order_id=order_id, account_id="A1", symbol=symbol,
                  side=side, qty=qty, limit_price=price)
    order.step = step
    return order


def test_clean_order_has_no_anomalies():
    order = _order()
    assert detect(order, [], 200.0, step=10) == []


def test_duplicate_order_is_flagged():
    past = _order(order_id="ORD-000001", step=2)
    order = _order(order_id="PENDING", step=5)
    reasons = detect(order, [past], 200.0, step=5)
    assert any("duplicate of ORD-000001" in r for r in reasons)


def test_price_far_from_reference_is_flagged():
    order = _order(price=230.0)
    reasons = detect(order, [], 200.0, step=10)
    assert any("15.0% away" in r for r in reasons)


def test_size_spike_against_own_history_is_flagged():
    history = [_order(order_id=f"ORD-00000{i}", qty=10, step=i)
               for i in range(1, 4)]
    order = _order(qty=50, step=10)
    reasons = detect(order, history, 200.0, step=10)
    assert any("more than 3x" in r for r in reasons)


def test_first_big_order_with_no_history_is_flagged():
    order = _order(qty=1_500, step=10)
    reasons = detect(order, [], 200.0, step=10)
    assert any("no prior history" in r for r in reasons)


def test_burst_of_orders_is_flagged():
    history = [_order(order_id=f"ORD-00000{i}", qty=10, step=20 + i)
               for i in range(1, 6)]
    order = _order(qty=10, step=26)
    reasons = detect(order, history, 200.0, step=26)
    assert any("burst" in r for r in reasons)


def test_old_orders_do_not_count_as_burst():
    history = [_order(order_id=f"ORD-00000{i}", qty=10, step=i)
               for i in range(1, 6)]
    order = _order(qty=10, step=50)
    reasons = detect(order, history, 200.0, step=50)
    assert not any("burst" in r for r in reasons)


def test_unknown_symbol_is_flagged():
    order = _order()
    assert detect(order, [], None, step=10) == ["unknown symbol"]
