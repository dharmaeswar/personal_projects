"""DeliveryService: ties pricing, dispatch, tracking, and refunds together.

Two in-memory stores model the persistence split: `orders` is the
relational record (PostgreSQL-style: one row per order, exact money in
integer cents), `events` is the document/event store (DynamoDB-style:
the ordered event log per order). The service never mixes the two —
money lives in the order row, history lives in the event log.
"""
from dataclasses import dataclass, field

from .dispatch import Driver, estimate_eta_minutes, match_driver
from .pricing import quote_delivery
from .refunds import Refund, RefundLedger
from .tracking import EventBroker, OrderEvent, advance_status


@dataclass
class Order:
    order_id: str
    restaurant_id: str
    distance_miles: float
    food_subtotal_cents: int
    status: str = "CREATED"
    delivery_fee_cents: int = 0
    surge: float = 1.0
    driver_id: str | None = None
    eta_minutes: int = 0


class DeliveryService:
    def __init__(self, drivers: list | None = None):
        self.drivers: list = list(drivers or [])
        self.orders: dict = {}          # order_id -> Order (relational row)
        self.broker = EventBroker()     # event log (document store)
        self.refunds = RefundLedger()
        self._seq = 0

    def _publish(self, order: Order, event_type: str, detail: str = "") -> None:
        self._seq += 1
        self.broker.publish("delivery-events", OrderEvent(
            seq=self._seq, order_id=order.order_id, event_type=event_type,
            status=order.status, detail=detail))

    def create_order(self, order_id: str, restaurant_id: str,
                     distance_miles: float, food_subtotal_cents: int) -> Order:
        if order_id in self.orders:
            raise ValueError(f"order {order_id} already exists")
        order = Order(order_id=order_id, restaurant_id=restaurant_id,
                      distance_miles=distance_miles,
                      food_subtotal_cents=food_subtotal_cents)
        self.orders[order_id] = order
        self._publish(order, "ORDER_CREATED", f"restaurant {restaurant_id}")
        return order

    def quote(self, order_id: str) -> dict:
        """Price the order and move it to QUOTED. Demand = open orders / online drivers."""
        order = self._get(order_id)
        active = sum(1 for o in self.orders.values()
                     if o.status not in ("DELIVERED", "CANCELLED"))
        online = sum(1 for d in self.drivers if d.online)
        quote = quote_delivery(order.distance_miles, 0,
                               order.food_subtotal_cents, active, online)
        order.delivery_fee_cents = quote.delivery_fee_cents
        order.surge = quote.surge
        order.status = advance_status(order.status, "QUOTED")
        self._publish(order, "ORDER_QUOTED",
                      f"fee {quote.delivery_fee_cents}c surge {quote.surge}x")
        return quote.as_dict()

    def assign_driver(self, order_id: str) -> Driver | None:
        """Match the best driver; returns None when nobody is available."""
        order = self._get(order_id)
        driver = match_driver(self.drivers, order_id)
        if driver is None:
            self._publish(order, "DRIVER_MATCH_FAILED", "no eligible driver")
            return None
        driver.active_deliveries += 1
        order.driver_id = driver.driver_id
        order.eta_minutes = estimate_eta_minutes(driver.distance_km,
                                                 driver.active_deliveries)
        order.status = advance_status(order.status, "ASSIGNED")
        self._publish(order, "DRIVER_ASSIGNED",
                      f"driver {driver.driver_id} eta {order.eta_minutes}m")
        return driver

    def advance(self, order_id: str, target: str) -> Order:
        order = self._get(order_id)
        order.status = advance_status(order.status, target)
        self._publish(order, f"ORDER_{target}", "")
        return order

    def refund(self, order_id: str, idempotency_key: str,
               reason: str, item_issue_cents: int = 0) -> Refund:
        order = self._get(order_id)
        refund = self.refunds.issue(
            refund_id=f"REF-{len(self.refunds.all_refunds()) + 1:04d}",
            order_id=order_id, idempotency_key=idempotency_key,
            status=order.status,
            delivery_fee_cents=order.delivery_fee_cents,
            food_subtotal_cents=order.food_subtotal_cents,
            reason=reason, item_issue_cents=item_issue_cents)
        self._publish(order, "REFUND_ISSUED",
                      f"{refund.total_cents}c reason={reason}")
        return refund

    def order_events(self, order_id: str) -> list:
        return self.broker.events_for(order_id)

    def _get(self, order_id: str) -> Order:
        try:
            return self.orders[order_id]
        except KeyError:
            raise ValueError(f"unknown order {order_id}")
