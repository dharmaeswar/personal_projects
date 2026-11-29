"""End-to-end demo: price streaming -> RFQ -> order book -> OMS/STP ->
execution analytics -> surveillance -> FIX + pre-trade checks ->
execution quality. Prints a short report.
"""

import json
import random

from fi_trading import (
    DESK_UNIVERSE,
    DealerQuote,
    ExecutionAnalytics,
    ExecutionQuality,
    FIXSession,
    Fill,
    OMS,
    OMSOrder,
    Order,
    OrderBook,
    OrderRequest,
    PreTradeChecks,
    PriceFeed,
    QualityFill,
    Quote,
    RFQ,
    RFQWorkflow,
    Surveillance,
    execution_report,
    parse_message,
)


def run_demo(seed: int = 7) -> dict:
    rng = random.Random(seed)
    report: dict = {"symbols": [], "rfq": {}, "book": {}, "oms": {}, "analytics": {}, "findings": []}

    # 1. Price streaming: seed quotes for the desk universe.
    feed = PriceFeed(stale_after_ms=5_000)
    mids = {}
    for i, inst in enumerate(DESK_UNIVERSE):
        mid = 95.0 + i * 1.25
        mids[inst.symbol] = mid
        feed.publish(Quote(inst.symbol, round(mid - 0.02, 2), round(mid + 0.02, 2),
                           10, 10, seq=1, timestamp_ms=1_000))
    report["symbols"] = feed.symbols

    # 2. RFQ: client buys 25mm UST-10Y; three dealers quote; best wins.
    rfq_flow = RFQWorkflow()
    rfq = RFQ("RFQ-001", "UST-10Y", "BUY", 25, created_ms=1_000, expiry_ms=30_000)
    rfq_flow.create(rfq)
    for j, dealer in enumerate(["Dealer-A", "Dealer-B", "Dealer-C"]):
        price = round(mids["UST-10Y"] + rng.choice([-0.03, 0.01, 0.04]), 2)
        rfq_flow.quote(DealerQuote("RFQ-001", dealer, price, 25, seq=j + 1), now_ms=2_000)
    winner = rfq_flow.execute("RFQ-001", now_ms=3_000)
    report["rfq"] = {"id": "RFQ-001", "winner": winner.dealer if winner else None,
                     "price": winner.price if winner else None,
                     "quotes": len(rfq.quotes)}

    # 3. Order book: seed resting orders, then a crossing order matches.
    book = OrderBook("UST-10Y")
    book.add(Order("O-001", "UST-10Y", "SELL", 97.48, 10, seq=1))
    book.add(Order("O-002", "UST-10Y", "SELL", 97.52, 15, seq=2))
    book.add(Order("O-003", "UST-10Y", "BUY", 97.46, 10, seq=3))
    trades = book.add(Order("O-004", "UST-10Y", "BUY", 97.52, 20, seq=4))
    report["book"] = {
        "trades": len(trades),
        "trade_prices": [t.price for t in trades],
        "best_bid_offer": book.best_bid_offer(),
    }

    # 4. OMS + STP: submit, fill from the book trades, audit trail.
    oms = OMS()
    oms.submit(OMSOrder("O-004", "UST-10Y", "BUY", 97.52, 20))
    for t in trades:
        oms.apply_fill("O-004", t.trade_id, t.price, t.quantity)
    report["oms"] = {
        "state": oms.orders["O-004"].state.value,
        "allocations": len(oms.allocations),
        "audit_events": len(oms.audit),
    }

    # 5. Execution analytics on the fills.
    analytics = ExecutionAnalytics()
    for t in trades:
        analytics.add_fill(Fill("UST-10Y", "BUY", t.price, t.quantity,
                                mid_at_order=mids["UST-10Y"],
                                vwap_benchmark=97.50))
    report["analytics"] = analytics.summary()

    # 6. Surveillance: one fat-finger order and one stale quote flagged.
    surv = Surveillance()
    findings = []
    findings += surv.check_order("UST-10Y", "BUY", 110.00, 25,
                                 reference_price=mids["UST-10Y"], avg_quantity=10.0)
    findings += surv.check_quote_stale("UST-2Y", quote_age_ms=12_000)
    findings += surv.check_self_trade("SG-FI-001", "SG-FI-001", "T0001")
    report["findings"] = [f"{f.rule} [{f.severity}] {f.detail}" for f in findings]

    # 7. Pre-trade checks + FIX: the order passes the gate, is sent to
    # the venue as a NewOrderSingle, and the ExecutionReport comes back.
    checks = PreTradeChecks()
    request = OrderRequest("C-100", "UST-10Y", "BUY", 20, 97.52)
    approved, reasons = checks.approve(request, mids["UST-10Y"])
    session = FIXSession()
    wire = session.send_new_order("C-100", "UST-10Y", "1", 20, 97.52)
    reply = execution_report(
        1, "O-100", "E-100", "2", "2", "C-100", "UST-10Y", "1",
        20, 20, 97.52, 20, 0,
    )
    received = session.receive(reply)
    report["fix"] = {
        "pre_trade_approved": approved,
        "pre_trade_reasons": reasons,
        "sent_msg_type": parse_message(wire)[35],
        "execution_report_status": received[39],
        "fills": received[14],
    }

    # 8. Execution quality: slippage vs arrival mid, breach alert, algo rank.
    quality = ExecutionQuality(alert_threshold_bps=10.0)
    quality.add_fill(QualityFill("UST-10Y", "BUY", 97.52, 10,
                                 mids["UST-10Y"], "TWAP"))
    quality.add_fill(QualityFill("UST-10Y", "BUY", 97.54, 10,
                                 mids["UST-10Y"], "VWAP"))
    quality.add_fill(QualityFill("UST-10Y", "BUY", 97.60, 10,
                                 mids["UST-10Y"], "LIMIT"))
    report["execution_quality"] = quality.summary()
    return report


if __name__ == "__main__":
    print(json.dumps(run_demo(), indent=2))
