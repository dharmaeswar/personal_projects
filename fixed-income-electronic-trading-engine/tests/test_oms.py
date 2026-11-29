from fi_trading import OMS, OMSOrder, OrderState


def test_submit_accepts_valid_order():
    oms = OMS()
    order = oms.submit(OMSOrder("O1", "UST-10Y", "BUY", 99.50, 10))
    assert order.state == OrderState.NEW
    assert oms.open_orders() == [order]


def test_submit_rejects_bad_side_and_quantity():
    oms = OMS()
    bad_side = oms.submit(OMSOrder("O1", "UST-10Y", "HOLD", 99.50, 10))
    assert bad_side.state == OrderState.REJECTED
    assert "invalid side" in bad_side.reject_reason
    bad_qty = oms.submit(OMSOrder("O2", "UST-10Y", "BUY", 99.50, 0))
    assert bad_qty.state == OrderState.REJECTED
    assert "quantity" in bad_qty.reject_reason


def test_submit_rejects_duplicate_order_id():
    oms = OMS()
    oms.submit(OMSOrder("O1", "UST-10Y", "BUY", 99.50, 10))
    dup = oms.submit(OMSOrder("O1", "UST-10Y", "BUY", 99.50, 10))
    assert dup.state == OrderState.REJECTED
    assert "duplicate" in dup.reject_reason


def test_partial_then_full_fill():
    oms = OMS()
    oms.submit(OMSOrder("O1", "UST-10Y", "BUY", 99.50, 10))
    alloc1 = oms.apply_fill("O1", "T0001", 99.50, 6)
    assert alloc1 is not None and alloc1.account == "SG-FI-001"
    assert oms.orders["O1"].state == OrderState.PARTIALLY_FILLED
    oms.apply_fill("O1", "T0002", 99.50, 4)
    assert oms.orders["O1"].state == OrderState.FILLED
    assert len(oms.allocations) == 2
    assert oms.open_orders() == []


def test_overfill_rejected():
    oms = OMS()
    oms.submit(OMSOrder("O1", "UST-10Y", "BUY", 99.50, 10))
    assert oms.apply_fill("O1", "T0001", 99.50, 11) is None
    assert oms.orders["O1"].filled == 0


def test_fill_for_unknown_or_cancelled_order_rejected():
    oms = OMS()
    assert oms.apply_fill("NOPE", "T0001", 99.50, 5) is None
    oms.submit(OMSOrder("O1", "UST-10Y", "BUY", 99.50, 10))
    assert oms.cancel("O1")
    assert oms.apply_fill("O1", "T0001", 99.50, 5) is None
    assert not oms.cancel("O1")  # already cancelled


def test_audit_trail_records_events():
    oms = OMS()
    oms.submit(OMSOrder("O1", "UST-10Y", "BUY", 99.50, 10))
    oms.apply_fill("O1", "T0001", 99.50, 10)
    events = [e.event for e in oms.audit]
    assert events == ["NEW", "FILL"]
    assert [e.seq for e in oms.audit] == [1, 2]
