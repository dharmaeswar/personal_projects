import pytest

from delivery.dispatch import Driver
from delivery.service import DeliveryService
from delivery.tracking import EventBroker, advance_status


def make_service():
    return DeliveryService(drivers=[
        Driver("DRV-1", rating=4.9, distance_km=1.2),
        Driver("DRV-2", rating=4.7, distance_km=3.5, active_deliveries=1),
    ])


def test_full_order_flow_to_delivered():
    svc = make_service()
    svc.create_order("ORD-1", "REST-1", 3.2, 2450)
    quote = svc.quote("ORD-1")
    assert quote["delivery_fee_cents"] == 299 + int(45 * 3.2)
    assert svc.orders["ORD-1"].status == "QUOTED"
    driver = svc.assign_driver("ORD-1")
    assert driver.driver_id == "DRV-1"
    assert svc.orders["ORD-1"].status == "ASSIGNED"
    for status in ("PICKED_UP", "EN_ROUTE", "DELIVERED"):
        svc.advance("ORD-1", status)
    assert svc.orders["ORD-1"].status == "DELIVERED"
    assert len(svc.order_events("ORD-1")) == 6  # created, quoted, assigned, 3 advances


def test_illegal_status_jump_rejected():
    with pytest.raises(ValueError):
        advance_status("CREATED", "DELIVERED")
    with pytest.raises(ValueError):
        advance_status("DELIVERED", "EN_ROUTE")


def test_cancel_before_pickup_refunds_everything():
    svc = make_service()
    svc.create_order("ORD-2", "REST-1", 2.0, 2000)
    svc.quote("ORD-2")
    refund = svc.refund("ORD-2", "key-1", "guest cancelled")
    assert refund.total_cents == 2000 + refund.delivery_fee_refund_cents
    assert refund.food_refund_cents == 2000


def test_cancel_after_pickup_refunds_half_fee():
    svc = make_service()
    svc.create_order("ORD-3", "REST-1", 2.0, 2000)
    svc.quote("ORD-3")
    svc.assign_driver("ORD-3")
    svc.advance("ORD-3", "PICKED_UP")
    fee = svc.orders["ORD-3"].delivery_fee_cents
    refund = svc.refund("ORD-3", "key-2", "guest cancelled")
    assert refund.delivery_fee_refund_cents == fee // 2
    assert refund.food_refund_cents == 2000


def test_delivered_order_refunds_only_item_issue():
    svc = make_service()
    svc.create_order("ORD-4", "REST-1", 2.0, 2000)
    svc.quote("ORD-4")
    svc.assign_driver("ORD-4")
    for status in ("PICKED_UP", "EN_ROUTE", "DELIVERED"):
        svc.advance("ORD-4", status)
    refund = svc.refund("ORD-4", "key-3", "missing item", item_issue_cents=450)
    assert refund.delivery_fee_refund_cents == 0
    assert refund.food_refund_cents == 450


def test_refund_idempotency_key_pays_once():
    svc = make_service()
    svc.create_order("ORD-5", "REST-1", 2.0, 2000)
    svc.quote("ORD-5")
    first = svc.refund("ORD-5", "key-dup", "guest cancelled")
    second = svc.refund("ORD-5", "key-dup", "guest cancelled")
    assert first.refund_id == second.refund_id
    assert len(svc.refunds.all_refunds()) == 1
    assert svc.refunds.total_refunded_cents() == first.total_cents


def test_no_driver_available_keeps_order_quoted():
    svc = DeliveryService(drivers=[])
    svc.create_order("ORD-6", "REST-1", 2.0, 2000)
    svc.quote("ORD-6")
    assert svc.assign_driver("ORD-6") is None
    assert svc.orders["ORD-6"].status == "QUOTED"


def test_duplicate_order_rejected():
    svc = make_service()
    svc.create_order("ORD-7", "REST-1", 2.0, 2000)
    with pytest.raises(ValueError):
        svc.create_order("ORD-7", "REST-1", 2.0, 2000)


def test_broker_notifies_subscribers():
    broker = EventBroker()
    seen = []
    broker.subscribe("delivery-events", seen.append)
    svc = make_service()
    svc.broker = broker
    svc.create_order("ORD-8", "REST-1", 1.0, 1000)
    assert len(seen) == 1
    assert seen[0].event_type == "ORDER_CREATED"
