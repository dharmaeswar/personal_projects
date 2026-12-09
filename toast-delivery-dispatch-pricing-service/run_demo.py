"""Demo: one order from creation to delivery, plus a refunded order."""
from delivery.assignment import optimize_dispatch
from delivery.dispatch import Driver
from delivery.matching import Candidate, compare_policies, run_batch
from delivery.money import format_cents
from delivery.service import DeliveryService


def main() -> None:
    svc = DeliveryService(drivers=[
        Driver("DRV-1", rating=4.9, distance_km=1.2),
        Driver("DRV-2", rating=4.7, distance_km=3.5, active_deliveries=1),
        Driver("DRV-3", rating=4.5, distance_km=8.0),
    ])
    order = svc.create_order("ORD-1001", "REST-42", distance_miles=3.2,
                             food_subtotal_cents=2450)
    quote = svc.quote("ORD-1001")
    print(f"quote: delivery fee {format_cents(quote['delivery_fee_cents'])} "
          f"surge {quote['surge']}x total {format_cents(quote['total_cents'])}")
    driver = svc.assign_driver("ORD-1001")
    print(f"assigned {driver.driver_id}, ETA {order.eta_minutes} min")
    for status in ("PICKED_UP", "EN_ROUTE", "DELIVERED"):
        svc.advance("ORD-1001", status)
    print(f"order ORD-1001 {order.status}; "
          f"{len(svc.order_events('ORD-1001'))} events published")

    svc.create_order("ORD-1002", "REST-42", distance_miles=1.0,
                     food_subtotal_cents=1800)
    svc.quote("ORD-1002")
    refund = svc.refund("ORD-1002", "key-ord1002-1", "guest cancelled")
    print(f"refund ORD-1002: {format_cents(refund.total_cents)} "
          f"(fee {format_cents(refund.delivery_fee_refund_cents)} + "
          f"food {format_cents(refund.food_refund_cents)})")
    print(f"ledger total refunded: {format_cents(svc.refunds.total_refunded_cents())}")

    # Batch dispatch: 3 orders, 3 drivers. Cost = 2*driver-to-pickup
    # distance + 10*active deliveries (the distance/load part of the
    # single-order matching score). The exact Hungarian solver picks
    # the minimum-total-cost assignment for the whole batch at once.
    cost = [
        [2.4, 17.0, 16.0],   # order 1: drivers at 1.2 / 3.5 / 8.0 km
        [4.0, 12.0, 10.0],   # order 2: drivers at 2.0 / 1.0 / 5.0 km
        [12.0, 15.0, 3.0],   # order 3: drivers at 6.0 / 2.5 / 1.5 km
    ]
    result = optimize_dispatch(cost)
    print(f"batch dispatch ({result.method}): pairs {result.pairs} "
          f"total cost {result.total_cost:.1f} "
          f"unassigned {result.unassigned_orders}")

    # Real-time matching platform: 8 requests in one zone, 3 drivers.
    # Decisions run inside a 5 ms latency budget; health shows match
    # rate, average ETA and the bottleneck zones.
    candidates = [
        Candidate("drv-a", "downtown", eta_min=4, idle_min=25, rating=4.9,
                  ml_score=0.9),
        Candidate("drv-b", "downtown", eta_min=2, idle_min=3, rating=4.5,
                  active_matches=1, ml_score=0.6),
        Candidate("drv-c", "downtown", eta_min=9, idle_min=45, rating=4.8,
                  ml_score=0.8),
    ]
    requests = [(f"req-{i}", "downtown") for i in range(8)]
    decisions, health = run_batch(requests, candidates)
    print(f"matching: {health.matched}/{health.requests} matched "
          f"(rate {health.match_rate:.2f}), avg ETA {health.avg_eta_min} min, "
          f"fairness spread {health.fairness_spread}, "
          f"bottleneck zones {health.bottleneck_zones()}")
    print(f"policy comparison: {compare_policies(requests, candidates)}")


if __name__ == "__main__":
    main()
