import pytest

from inventory_orchestration.stores import StoreError, StoreReplenishmentPlanner


def seeded():
    p = StoreReplenishmentPlanner()
    p.add_store_sku("STORE-1", "SKU-1", on_hand=20, min_level=15,
                    max_level=100, daily_sales=10, safety=5)
    p.add_dc_stock("DC-FAR", "SKU-1", available=200, lead_days=4)
    p.add_dc_stock("DC-NEAR", "SKU-1", available=50, lead_days=1)
    return p


def test_days_of_cover_and_trigger():
    p = seeded()
    assert p.days_of_cover("STORE-1", "SKU-1") == 2.0
    assert p.needs_replenishment("STORE-1", "SKU-1", lead_days=2) is True
    p.receive_shipment("STORE-1", "SKU-1", 80)
    assert p.needs_replenishment("STORE-1", "SKU-1", lead_days=2) is False


def test_zero_sales_infinite_cover():
    p = StoreReplenishmentPlanner()
    p.add_store_sku("S", "K", on_hand=3, min_level=1, max_level=9, daily_sales=0)
    assert p.days_of_cover("S", "K") == float("inf")


def test_plan_nearest_dc_first_capped_at_capacity():
    p = seeded()
    plan = p.plan_replenishment("STORE-1", "SKU-1", "k1")
    assert plan["requested"] == 80 and plan["planned"] == 80
    assert plan["shortfall"] == 0
    assert plan["lines"] == [{"dc": "DC-NEAR", "qty": 50, "lead_days": 1},
                             {"dc": "DC-FAR", "qty": 30, "lead_days": 4}]


def test_plan_shortfall_reported_not_padded():
    p = StoreReplenishmentPlanner()
    p.add_store_sku("S", "K", on_hand=0, min_level=5, max_level=100, daily_sales=1)
    p.add_dc_stock("DC", "K", available=30, lead_days=2)
    plan = p.plan_replenishment("S", "K", "k")
    assert plan["planned"] == 30 and plan["shortfall"] == 70


def test_plan_idempotent_no_double_ship():
    p = seeded()
    first = p.plan_replenishment("STORE-1", "SKU-1", "same")
    again = p.plan_replenishment("STORE-1", "SKU-1", "same")
    assert again is first
    assert p.dcs["DC-NEAR"]["SKU-1"] == 0  # consumed once only


def test_available_to_promise_protects_safety_stock():
    p = seeded()
    assert p.available_to_promise("STORE-1", "SKU-1", reserved=3) == 12
    assert p.available_to_promise("STORE-1", "SKU-1", reserved=99) == 0


def test_receive_updates_on_hand_and_event():
    p = seeded()
    assert p.receive_shipment("STORE-1", "SKU-1", 80) == 100
    assert p.events[-1]["topic"] == "stores.shipment_received"


def test_bad_inputs_rejected():
    p = seeded()
    with pytest.raises(StoreError):
        p.add_store_sku("S", "K", on_hand=0, min_level=10, max_level=5, daily_sales=1)
    with pytest.raises(StoreError):
        p.plan_replenishment("NOPE", "SKU-1", "k")
    with pytest.raises(StoreError):
        p.receive_shipment("STORE-1", "SKU-1", 0)
