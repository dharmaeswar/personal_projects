"""Demo: one order from creation to delivery, plus a refunded order."""
from delivery.dispatch import Driver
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


if __name__ == "__main__":
    main()
