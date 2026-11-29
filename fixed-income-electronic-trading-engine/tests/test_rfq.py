from fi_trading import DealerQuote, RFQ, RFQWorkflow


def _rfq():
    flow = RFQWorkflow()
    rfq = RFQ("RFQ-1", "UST-10Y", "BUY", 25, created_ms=1000, expiry_ms=30000)
    flow.create(rfq)
    return flow, rfq


def test_best_quote_is_lowest_ask_for_client_buy():
    flow, rfq = _rfq()
    assert flow.quote(DealerQuote("RFQ-1", "A", 99.55, 25, seq=1), now_ms=2000)
    assert flow.quote(DealerQuote("RFQ-1", "B", 99.51, 25, seq=2), now_ms=2000)
    assert flow.quote(DealerQuote("RFQ-1", "C", 99.53, 25, seq=3), now_ms=2000)
    winner = flow.execute("RFQ-1", now_ms=3000)
    assert winner.dealer == "B" and winner.price == 99.51


def test_best_quote_is_highest_bid_for_client_sell():
    flow = RFQWorkflow()
    flow.create(RFQ("RFQ-2", "UST-5Y", "SELL", 10, created_ms=1000, expiry_ms=30000))
    flow.quote(DealerQuote("RFQ-2", "A", 99.40, 10, seq=1), now_ms=2000)
    flow.quote(DealerQuote("RFQ-2", "B", 99.46, 10, seq=2), now_ms=2000)
    winner = flow.execute("RFQ-2", now_ms=3000)
    assert winner.dealer == "B" and winner.price == 99.46


def test_quote_after_expiry_rejected():
    flow, rfq = _rfq()
    assert not flow.quote(DealerQuote("RFQ-1", "A", 99.50, 25, seq=1), now_ms=31000)
    assert rfq.quotes == []


def test_insufficient_quantity_quote_rejected():
    flow, rfq = _rfq()
    assert not flow.quote(DealerQuote("RFQ-1", "A", 99.50, 10, seq=1), now_ms=2000)
    assert rfq.quotes == []


def test_execute_with_no_quotes_returns_none():
    flow, rfq = _rfq()
    assert flow.execute("RFQ-1", now_ms=2000) is None


def test_execute_after_expiry_marks_expired():
    flow, rfq = _rfq()
    flow.quote(DealerQuote("RFQ-1", "A", 99.50, 25, seq=1), now_ms=2000)
    assert flow.execute("RFQ-1", now_ms=31000) is None
    assert rfq.expired


def test_quote_for_unknown_rfq_rejected():
    flow, _ = _rfq()
    assert not flow.quote(DealerQuote("RFQ-9", "A", 99.50, 25, seq=1), now_ms=2000)
    assert flow.execute("RFQ-9", now_ms=2000) is None


def test_second_execute_returns_same_winner():
    flow, rfq = _rfq()
    flow.quote(DealerQuote("RFQ-1", "A", 99.50, 25, seq=1), now_ms=2000)
    first = flow.execute("RFQ-1", now_ms=3000)
    assert flow.execute("RFQ-1", now_ms=4000) is first
