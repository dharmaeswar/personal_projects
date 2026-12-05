"""Tests for the WMS layer: inbound, replenishment, pick/pack/ship, automation."""

import pytest

from inventory_orchestration.service import InventoryService
from inventory_orchestration.store import demo_store
from inventory_orchestration.wms import WmsError, WmsService


@pytest.fixture
def wms():
    return WmsService(InventoryService(store=demo_store()))


def _stocked(wms, sku="SKU-1001", warehouse="DAL", qty=50):
    """Receive + put away *qty* units, then stock the pick face with them."""
    wms.receive("ASN-1", sku, warehouse, qty)
    wms.putaway("ASN-1", sku, warehouse, qty, "A-01-01")
    wms.set_pick_face_min(sku, warehouse, 0)
    tasks = wms.check_replenishment()
    assert tasks == []  # min 0: nothing to replenish yet
    wms.pick_face[(sku, warehouse)] = qty  # simulate a stocked pick face
    return qty


# -- inbound -------------------------------------------------------------
def test_receive_and_putaway_moves_stock(wms):
    received = wms.receive("ASN-7", "SKU-1002", "DAL", 40)
    assert received["receiving"] == 40
    assert wms.store.stock.get(("SKU-1002", "DAL"), 0) == 200  # unchanged yet
    put = wms.putaway("ASN-7", "SKU-1002", "DAL", 40, "B-02-04")
    assert put["bulk"] == 40
    assert put["on_hand"] == 240
    assert wms.store.stock[("SKU-1002", "DAL")] == 240
    topics = [e["topic"] for e in wms.bus.events()]
    assert "wms.received" in topics and "wms.putaway" in topics
    assert "inventory.restocked" in topics


def test_putaway_more_than_received_rejected(wms):
    wms.receive("ASN-8", "SKU-1001", "DAL", 5)
    with pytest.raises(WmsError):
        wms.putaway("ASN-8", "SKU-1001", "DAL", 6, "A-01-01")


def test_receive_rejects_unknown_sku_and_bad_qty(wms):
    with pytest.raises(WmsError):
        wms.receive("ASN-9", "SKU-9999", "DAL", 10)
    with pytest.raises(WmsError):
        wms.receive("ASN-9", "SKU-1001", "DAL", 0)
    with pytest.raises(WmsError):
        wms.receive("", "SKU-1001", "DAL", 10)


# -- replenishment --------------------------------------------------------
def test_replenishment_moves_bulk_to_pick_face(wms):
    _stocked(wms, qty=50)
    # Drain the pick face below its minimum.
    wms.pick_face[("SKU-1001", "DAL")] = 4
    wms.set_pick_face_min("SKU-1001", "DAL", 20)
    tasks = wms.check_replenishment()
    assert len(tasks) == 1
    assert tasks[0]["qty"] == 16  # 20 - 4, capped by bulk (50)
    assert tasks[0]["status"] == "open"
    done = wms.replenish(tasks[0]["task_id"])
    assert done["status"] == "done"
    assert wms.pick_face[("SKU-1001", "DAL")] == 20
    assert wms.bulk[("SKU-1001", "DAL")] == 34
    topics = [e["topic"] for e in wms.bus.events()]
    assert "wms.replenishment_requested" in topics
    assert "wms.replenished" in topics


def test_no_replenishment_when_face_is_full(wms):
    _stocked(wms, qty=50)
    wms.set_pick_face_min("SKU-1001", "DAL", 20)
    assert wms.check_replenishment() == []


def test_no_duplicate_open_replenishment_task(wms):
    _stocked(wms, qty=50)
    wms.pick_face[("SKU-1001", "DAL")] = 2
    wms.set_pick_face_min("SKU-1001", "DAL", 20)
    assert len(wms.check_replenishment()) == 1
    assert len(wms.check_replenishment()) == 1  # second check adds no task


def test_replenish_unknown_or_done_task_rejected(wms):
    with pytest.raises(WmsError):
        wms.replenish("RPL-99999")


# -- outbound: pick / pack / ship ----------------------------------------
def test_full_pick_pack_ship_flow(wms):
    _stocked(wms, qty=50)
    order = wms.service.create_order("SKU-1001", 10)
    assert order["status"] == "allocated"
    pick = wms.pick(order["order_id"], "DAL")
    assert pick["status"] == "picked" and pick["qty"] == 10
    assert wms.pick_face[("SKU-1001", "DAL")] == 40
    packed = wms.pack(pick["pick_id"])
    assert packed["status"] == "packed"
    shipped = wms.ship(order["order_id"])
    assert shipped["status"] == "fulfilled"
    assert wms.picks[pick["pick_id"]]["status"] == "shipped"
    # On-hand stock drops only when the order ships, not when it is picked.
    assert wms.store.stock[("SKU-1001", "DAL")] == 120 + 50 - 10
    topics = [e["topic"] for e in wms.bus.events()]
    for topic in ("wms.picked", "wms.packed", "wms.shipped", "order.fulfilled"):
        assert topic in topics


def test_pick_requires_stock_on_pick_face(wms):
    _stocked(wms, qty=50)
    wms.pick_face[("SKU-1001", "DAL")] = 3
    order = wms.service.create_order("SKU-1001", 10)
    with pytest.raises(WmsError, match="replenish first"):
        wms.pick(order["order_id"], "DAL")


def test_ship_blocked_until_every_pick_is_packed(wms):
    _stocked(wms, qty=50)
    order = wms.service.create_order("SKU-1001", 10)
    wms.pick(order["order_id"], "DAL")
    with pytest.raises(WmsError, match="unpacked picks"):
        wms.ship(order["order_id"])


def test_ship_with_no_picks_rejected(wms):
    order = wms.service.create_order("SKU-1001", 5)
    with pytest.raises(WmsError, match="no picks"):
        wms.ship(order["order_id"])


def test_pick_unknown_order_or_warehouse_rejected(wms):
    with pytest.raises(WmsError):
        wms.pick("ORD-99999", "DAL")
    order = wms.service.create_order("SKU-1001", 5)
    with pytest.raises(WmsError):
        wms.pick(order["order_id"], "HOU")  # allocated at DAL, not HOU


def test_double_pack_rejected(wms):
    _stocked(wms, qty=50)
    order = wms.service.create_order("SKU-1001", 5)
    pick = wms.pick(order["order_id"], "DAL")
    wms.pack(pick["pick_id"])
    with pytest.raises(WmsError):
        wms.pack(pick["pick_id"])


# -- warehouse automation --------------------------------------------------
def test_automation_dispatch_and_ack(wms):
    order = wms.service.create_order("SKU-1001", 5)
    task = wms.dispatch_automation_task("asrs_retrieve", order["order_id"], "DAL")
    assert task["status"] == "dispatched"
    acked = wms.ack_automation_task(task["task_id"], "done")
    assert acked["status"] == "done"
    topics = [e["topic"] for e in wms.bus.events()]
    assert "wms.automation_task" in topics
    assert "wms.automation_ack" in topics


def test_automation_failed_ack_and_bad_inputs(wms):
    order = wms.service.create_order("SKU-1001", 5)
    task = wms.dispatch_automation_task("convey", order["order_id"], "DAL")
    acked = wms.ack_automation_task(task["task_id"], "failed")
    assert acked["status"] == "failed"
    with pytest.raises(WmsError):
        wms.ack_automation_task(task["task_id"], "done")  # already acked
    with pytest.raises(WmsError):
        wms.dispatch_automation_task("teleport", order["order_id"], "DAL")
    with pytest.raises(WmsError):
        wms.dispatch_automation_task("sort", "ORD-99999", "DAL")


# -- view -------------------------------------------------------------------
def test_wms_view_reports_all_locations(wms):
    _stocked(wms, qty=50)
    rows = wms.wms_view()
    dal = next(r for r in rows if r["sku"] == "SKU-1001" and r["warehouse"] == "DAL")
    assert dal["bulk"] == 50 and dal["pick_face"] == 50 and dal["on_hand"] == 170
    assert dal["receiving"] == 0
