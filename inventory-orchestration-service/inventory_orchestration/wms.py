"""Warehouse Management Systems (WMS) layer: inbound receiving and putaway,
replenishment, outbound pick / pack / ship, and warehouse-automation
integration.

Built on top of :class:`InventoryService`: receiving holds units in a
receiving area, putaway moves them into on-hand stock (in bulk storage),
replenishment moves units from bulk storage to the pick face, and pick /
pack / ship walks an allocated order across the warehouse floor. Every step
publishes a validated event on the shared bus, so WMS, warehouse automation
and connected systems stay consistent without calling each other directly.

Demo project. Synthetic data only.
"""

import threading

from .service import InventoryService, OrderError


class WmsError(ValueError):
    """Raised for bad WMS requests (unknown SKU, bad quantity, bad state)."""


def _check_qty(qty):
    if not isinstance(qty, int) or isinstance(qty, bool) or qty <= 0:
        raise WmsError(f"qty must be a positive int, got {qty!r}")


class WmsService:
    """WMS operations for one warehouse network. Shares the store and event
    bus of the wrapped :class:`InventoryService`."""

    def __init__(self, service=None):
        self.service = service or InventoryService()
        self.store = self.service.store
        self.bus = self.service.bus
        self._lock = threading.Lock()
        self.receiving = {}  # (sku, warehouse) -> units received, not put away
        self.bulk = {}  # (sku, warehouse) -> units in bulk storage
        self.pick_face = {}  # (sku, warehouse) -> units on the pick face
        self._pick_min = {}  # (sku, warehouse) -> replenish when below this
        self.picks = {}  # pick_id -> pick record
        self.replen_tasks = {}  # task_id -> replenishment task
        self.automation_tasks = {}  # task_id -> automation task
        self._pick_seq = 0
        self._replen_seq = 0
        self._auto_seq = 0

    # -- helpers ---------------------------------------------------------
    def _check_sku_warehouse(self, sku, warehouse):
        if sku not in self.store.skus:
            raise WmsError(f"unknown sku: {sku}")
        if warehouse not in self.store.warehouses:
            raise WmsError(f"unknown warehouse: {warehouse}")

    def _next_id(self, prefix, seq_name):
        seq = getattr(self, seq_name) + 1
        setattr(self, seq_name, seq)
        return f"{prefix}-{seq:05d}"

    # -- inbound: receive + putaway --------------------------------------
    def receive(self, asn_id, sku, warehouse, qty):
        """Book an inbound shipment (ASN) into the receiving area."""
        if not isinstance(asn_id, str) or not asn_id:
            raise WmsError(f"asn_id must be a non-empty string, got {asn_id!r}")
        self._check_sku_warehouse(sku, warehouse)
        _check_qty(qty)
        with self._lock:
            key = (sku, warehouse)
            self.receiving[key] = self.receiving.get(key, 0) + qty
            self.bus.publish(
                "wms.received",
                {"asn_id": asn_id, "sku": sku, "warehouse": warehouse, "qty": qty},
            )
            return {
                "asn_id": asn_id,
                "sku": sku,
                "warehouse": warehouse,
                "qty": qty,
                "receiving": self.receiving[key],
            }

    def putaway(self, asn_id, sku, warehouse, qty, location):
        """Move received units into bulk storage and on-hand stock."""
        if not isinstance(location, str) or not location:
            raise WmsError(f"location must be a non-empty string, got {location!r}")
        self._check_sku_warehouse(sku, warehouse)
        _check_qty(qty)
        with self._lock:
            key = (sku, warehouse)
            if self.receiving.get(key, 0) < qty:
                raise WmsError(
                    f"only {self.receiving.get(key, 0)} units of {sku} received "
                    f"at {warehouse}, cannot put away {qty}"
                )
            self.receiving[key] -= qty
            self.bulk[key] = self.bulk.get(key, 0) + qty
            # Putaway makes the units sellable: add them to on-hand stock.
            self.service.restock(sku, warehouse, qty)
            self.bus.publish(
                "wms.putaway",
                {
                    "asn_id": asn_id,
                    "sku": sku,
                    "warehouse": warehouse,
                    "qty": qty,
                    "location": location,
                },
            )
            return {
                "asn_id": asn_id,
                "sku": sku,
                "warehouse": warehouse,
                "qty": qty,
                "location": location,
                "bulk": self.bulk[key],
                "on_hand": self.store.stock.get(key, 0),
            }

    # -- replenishment: bulk -> pick face ---------------------------------
    def set_pick_face_min(self, sku, warehouse, min_qty):
        """Replenish the pick face whenever it drops below *min_qty*."""
        self._check_sku_warehouse(sku, warehouse)
        if not isinstance(min_qty, int) or isinstance(min_qty, bool) or min_qty < 0:
            raise WmsError(f"min_qty must be a non-negative int, got {min_qty!r}")
        with self._lock:
            self._pick_min[(sku, warehouse)] = min_qty
            return {"sku": sku, "warehouse": warehouse, "min_qty": min_qty}

    def check_replenishment(self):
        """Create a replenishment task for every pick face below its minimum
        that still has units in bulk storage. Returns the open tasks."""
        with self._lock:
            for (sku, warehouse), minimum in sorted(self._pick_min.items()):
                face = self.pick_face.get((sku, warehouse), 0)
                bulk = self.bulk.get((sku, warehouse), 0)
                if face >= minimum or bulk <= 0:
                    continue
                open_task = any(
                    t["sku"] == sku
                    and t["warehouse"] == warehouse
                    and t["status"] == "open"
                    for t in self.replen_tasks.values()
                )
                if open_task:
                    continue
                qty = min(minimum - face, bulk)
                task_id = self._next_id("RPL", "_replen_seq")
                task = {
                    "task_id": task_id,
                    "sku": sku,
                    "warehouse": warehouse,
                    "qty": qty,
                    "status": "open",
                }
                self.replen_tasks[task_id] = task
                self.bus.publish(
                    "wms.replenishment_requested",
                    {"task_id": task_id, "sku": sku, "warehouse": warehouse, "qty": qty},
                )
            return [dict(t) for t in self.replen_tasks.values() if t["status"] == "open"]

    def replenish(self, task_id):
        """Move the task's units from bulk storage onto the pick face."""
        with self._lock:
            task = self.replen_tasks.get(task_id)
            if task is None:
                raise WmsError(f"unknown replenishment task: {task_id}")
            if task["status"] != "open":
                raise WmsError(f"task {task_id} is {task['status']}, cannot replenish")
            key = (task["sku"], task["warehouse"])
            if self.bulk.get(key, 0) < task["qty"]:
                raise WmsError(
                    f"only {self.bulk.get(key, 0)} units in bulk for "
                    f"{task['sku']} at {task['warehouse']}"
                )
            self.bulk[key] -= task["qty"]
            self.pick_face[key] = self.pick_face.get(key, 0) + task["qty"]
            task["status"] = "done"
            self.bus.publish(
                "wms.replenished",
                {
                    "task_id": task_id,
                    "sku": task["sku"],
                    "warehouse": task["warehouse"],
                    "qty": task["qty"],
                },
            )
            return dict(task)

    # -- outbound: pick / pack / ship -------------------------------------
    def pick(self, order_id, warehouse):
        """Pick the order's allocated units for *warehouse* off the pick face."""
        with self._lock:
            order = self.store.orders.get(order_id)
            if order is None:
                raise WmsError(f"unknown order: {order_id}")
            if order["status"] not in ("allocated", "backordered"):
                raise WmsError(f"order {order_id} is {order['status']}, cannot pick")
            alloc = next(
                (a for a in order["allocations"] if a["warehouse"] == warehouse), None
            )
            if alloc is None:
                raise WmsError(f"order {order_id} has no allocation at {warehouse}")
            key = (order["sku"], warehouse)
            if self.pick_face.get(key, 0) < alloc["qty"]:
                raise WmsError(
                    f"pick face holds {self.pick_face.get(key, 0)} units of "
                    f"{order['sku']} at {warehouse}, need {alloc['qty']} — replenish first"
                )
            self.pick_face[key] -= alloc["qty"]
            pick_id = self._next_id("PCK", "_pick_seq")
            pick = {
                "pick_id": pick_id,
                "order_id": order_id,
                "sku": order["sku"],
                "warehouse": warehouse,
                "qty": alloc["qty"],
                "status": "picked",
            }
            self.picks[pick_id] = pick
            self.bus.publish(
                "wms.picked",
                {
                    "pick_id": pick_id,
                    "order_id": order_id,
                    "sku": order["sku"],
                    "warehouse": warehouse,
                    "qty": alloc["qty"],
                },
            )
            return dict(pick)

    def pack(self, pick_id):
        """Pack a picked order line; it must be picked first."""
        with self._lock:
            pick = self.picks.get(pick_id)
            if pick is None:
                raise WmsError(f"unknown pick: {pick_id}")
            if pick["status"] != "picked":
                raise WmsError(f"pick {pick_id} is {pick['status']}, cannot pack")
            pick["status"] = "packed"
            self.bus.publish(
                "wms.packed",
                {
                    "pick_id": pick_id,
                    "order_id": pick["order_id"],
                    "sku": pick["sku"],
                    "warehouse": pick["warehouse"],
                    "qty": pick["qty"],
                },
            )
            return dict(pick)

    def ship(self, order_id):
        """Ship an order once every pick for it is packed. Consumes the
        reservation and decrements on-hand stock, like fulfilment."""
        with self._lock:
            order = self.store.orders.get(order_id)
            if order is None:
                raise WmsError(f"unknown order: {order_id}")
            picks = [p for p in self.picks.values() if p["order_id"] == order_id]
            if not picks:
                raise WmsError(f"order {order_id} has no picks yet, cannot ship")
            unpacked = [p["pick_id"] for p in picks if p["status"] != "packed"]
            if unpacked:
                raise WmsError(
                    f"order {order_id} has unpacked picks {unpacked}, cannot ship"
                )
            fulfilled = self.service.fulfill_order(order_id)
            for pick in picks:
                pick["status"] = "shipped"
            self.bus.publish(
                "wms.shipped",
                {"order_id": order_id, "sku": order["sku"], "qty": order["allocated_qty"]},
            )
            return dict(fulfilled)

    # -- warehouse automation integration ----------------------------------
    def dispatch_automation_task(self, kind, order_id, warehouse):
        """Hand a task to warehouse automation (conveyor, ASRS, sorter)."""
        if kind not in ("convey", "asrs_retrieve", "sort"):
            raise WmsError(f"unknown automation kind: {kind!r}")
        if order_id not in self.store.orders:
            raise WmsError(f"unknown order: {order_id}")
        if warehouse not in self.store.warehouses:
            raise WmsError(f"unknown warehouse: {warehouse}")
        with self._lock:
            task_id = self._next_id("AUT", "_auto_seq")
            task = {
                "task_id": task_id,
                "kind": kind,
                "order_id": order_id,
                "warehouse": warehouse,
                "status": "dispatched",
            }
            self.automation_tasks[task_id] = task
            self.bus.publish(
                "wms.automation_task",
                {
                    "task_id": task_id,
                    "kind": kind,
                    "order_id": order_id,
                    "warehouse": warehouse,
                },
            )
            return dict(task)

    def ack_automation_task(self, task_id, result):
        """Record the automation system's answer: done or failed."""
        if result not in ("done", "failed"):
            raise WmsError(f"result must be 'done' or 'failed', got {result!r}")
        with self._lock:
            task = self.automation_tasks.get(task_id)
            if task is None:
                raise WmsError(f"unknown automation task: {task_id}")
            if task["status"] != "dispatched":
                raise WmsError(f"task {task_id} is {task['status']}, cannot ack")
            task["status"] = result
            self.bus.publish(
                "wms.automation_ack", {"task_id": task_id, "result": result}
            )
            return dict(task)

    def list_automation_tasks(self):
        with self._lock:
            return [dict(t) for t in self.automation_tasks.values()]

    def wms_view(self):
        """One row per SKU/warehouse: receiving, bulk, pick face, on hand."""
        with self._lock:
            rows = []
            for sku in sorted(self.store.skus):
                for code in sorted(self.store.warehouses):
                    key = (sku, code)
                    rows.append(
                        {
                            "sku": sku,
                            "warehouse": code,
                            "receiving": self.receiving.get(key, 0),
                            "bulk": self.bulk.get(key, 0),
                            "pick_face": self.pick_face.get(key, 0),
                            "on_hand": self.store.stock.get(key, 0),
                        }
                    )
            return rows
