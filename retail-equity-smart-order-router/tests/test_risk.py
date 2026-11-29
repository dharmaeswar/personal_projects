from router.risk import Order, RiskEngine, RiskLimits


def _order(**kw):
    base = dict(order_id="O-1", symbol="ACME", side="BUY", quantity=100,
                limit_price=100.00)
    base.update(kw)
    return Order(**base)


def test_clean_order_passes():
    eng = RiskEngine()
    results = eng.check(_order(), reference_price=100.00)
    assert len(results) == 1 and results[0].passed


def test_fat_finger_rejected():
    eng = RiskEngine()
    results = eng.check(_order(limit_price=120.00), reference_price=100.00)
    assert any(r.name == "fat_finger" and not r.passed for r in results)


def test_oversize_notional_rejected():
    eng = RiskEngine()
    results = eng.check(_order(quantity=5_000), reference_price=100.00)
    assert any(r.name == "notional" and not r.passed for r in results)


def test_oversize_quantity_rejected():
    eng = RiskEngine()
    results = eng.check(_order(quantity=20_000), reference_price=1.00)
    assert any(r.name == "quantity" and not r.passed for r in results)


def test_position_limit_rejected():
    eng = RiskEngine(limits=RiskLimits(max_position_shares=150))
    results = eng.check(_order(quantity=200), reference_price=100.00)
    assert any(r.name == "position" and not r.passed for r in results)


def test_kill_switch_blocks_everything():
    eng = RiskEngine()
    eng.halt()
    results = eng.check(_order(), reference_price=100.00)
    assert len(results) == 1 and results[0].name == "kill_switch"
    eng.resume()
    assert eng.check(_order(), reference_price=100.00)[0].passed


def test_record_fill_updates_position_and_notional():
    eng = RiskEngine()
    order = _order()
    eng.record_fill(order, fill_price=100.00, fill_qty=100)
    assert eng.positions["ACME"] == 100
    assert eng.daily_notional == 10_000.0


def test_sell_reduces_position():
    eng = RiskEngine()
    eng.record_fill(_order(side="BUY"), 100.00, 100)
    eng.record_fill(_order(side="SELL"), 100.00, 40)
    assert eng.positions["ACME"] == 60
