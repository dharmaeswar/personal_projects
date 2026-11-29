"""Demo: route a retail buy order through the risk engine, router and monitor."""

from router.experiments import run_experiment
from router.monitor import Monitor
from router.risk import Order, RiskEngine
from router.router import SmartRouter
from router.venues import Quote, QuoteBook

SYMBOL = "ACME"


def seeded_book() -> QuoteBook:
    book = QuoteBook(SYMBOL)
    for venue, bid, ask, size in (
        ("NYSE", 100.00, 100.02, 500),
        ("NASDAQ", 100.00, 100.01, 800),
        ("BATS", 99.99, 100.02, 600),
        ("IEX", 100.00, 100.02, 300),
        ("DARK", 100.00, 100.02, 1_000),
    ):
        book.add(Quote(SYMBOL, venue, bid, ask, size, size, timestamp_ms=0))
    return book


def main() -> None:
    book = seeded_book()
    bid, ask = book.nbbo()
    print(f"NBBO {SYMBOL}: {bid.bid:.2f} x {ask.ask:.2f} (mid {bid.mid:.2f})")

    engine = RiskEngine()
    monitor = Monitor()
    order = Order("O-100", SYMBOL, "BUY", 1_200, limit_price=100.05)
    checks = engine.check(order, reference_price=100.01)
    print(f"Risk checks: {[c.name for c in checks if c.passed]}")
    assert all(c.passed for c in checks)

    router = SmartRouter(book, dark_first=True)
    result = router.route(order)
    for fill in result.fills:
        engine.record_fill(order, fill.price, fill.quantity)
    monitor.record_route(result.filled_qty, order.quantity, "DARK", 0.45)
    print(f"Routed {order.quantity} shares: {result.filled_qty} filled "
          f"across {[f.venue for f in result.fills]}, VWAP {result.vwap:.4f}, "
          f"fees {result.total_fees_bps:.2f} bps, unfilled {result.unfilled}")
    print(f"Monitor: {monitor.summary()}")

    bad = Order("O-101", SYMBOL, "BUY", 100, limit_price=120.00)
    rejects = [c for c in engine.check(bad, 100.01) if not c.passed]
    print(f"Fat-finger order rejected: {[c.name for c in rejects]}")
    monitor.record_reject("fat_finger")

    print("\nRouting experiment (40 seeded orders, seed 7):")
    for r in run_experiment(count=40, seed=7):
        print(f"  {r.strategy}: fill rate {r.fill_rate:.1%}, "
              f"VWAP vs mid {r.avg_vwap_vs_mid_bps} bps, "
              f"fees {r.avg_fee_bps} bps, unfilled {r.unfilled_shares}")


if __name__ == "__main__":
    main()
