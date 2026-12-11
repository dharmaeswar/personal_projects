"""Stores & supply-chain replenishment layer (added Dec 11, 2026).

Models the store side of a retail network: per-store on-hand, presentation
minimum and capacity maximum per SKU, forecast daily sales, days of cover,
distribution-center-to-store replenishment planning (nearest DC first,
capped at store capacity, shortfalls reported plainly), and a
guest availability check for pickup/checkout that never promises safety
stock. Planning is idempotent per key, so a retried request in a
distributed system never double-ships. Every plan appends an event record
(the shape a Kafka producer would publish to a stores topic).

Demo project. Synthetic data only; no real retailer data.
"""

import threading


class StoreError(ValueError):
    """Raised for bad store requests (unknown store/SKU, bad quantity)."""


class StoreReplenishmentPlanner:
    def __init__(self):
        self._lock = threading.Lock()
        self.stores = {}   # store_id -> {sku: dict(on_hand, min_level, max_level, daily_sales, safety)}
        self.dcs = {}      # dc_id -> {sku: available}
        self._dc_lead = {} # dc_id -> lead days
        self.plans = {}    # idempotency_key -> plan
        self.events = []   # append-only event records
        self._seq = 0

    def add_store_sku(self, store_id, sku, on_hand, min_level, max_level,
                      daily_sales, safety=0):
        if min(on_hand, min_level, max_level, safety) < 0 or daily_sales < 0:
            raise StoreError("levels and sales must be non-negative")
        if max_level < min_level:
            raise StoreError("max_level must be >= min_level")
        with self._lock:
            self.stores.setdefault(store_id, {})[sku] = dict(
                on_hand=on_hand, min_level=min_level, max_level=max_level,
                daily_sales=daily_sales, safety=safety)

    def add_dc_stock(self, dc_id, sku, available, lead_days):
        if available < 0 or lead_days < 0:
            raise StoreError("available and lead_days must be non-negative")
        with self._lock:
            self.dcs.setdefault(dc_id, {})[sku] = available
            self._dc_lead[dc_id] = lead_days

    def _row(self, store_id, sku):
        try:
            return self.stores[store_id][sku]
        except KeyError:
            raise StoreError(f"unknown store/sku: {store_id}/{sku}")

    def days_of_cover(self, store_id, sku):
        row = self._row(store_id, sku)
        if row["daily_sales"] == 0:
            return float("inf")
        return row["on_hand"] / row["daily_sales"]

    def needs_replenishment(self, store_id, sku, lead_days=2):
        """True when forecast sales over the lead time would breach the
        presentation minimum before a shipment could arrive."""
        row = self._row(store_id, sku)
        return row["on_hand"] - row["daily_sales"] * lead_days <= row["min_level"]

    def available_to_promise(self, store_id, sku, reserved=0):
        """Units a guest pickup/checkout flow may promise: on-hand minus
        already-reserved units minus safety stock, never below zero."""
        if reserved < 0:
            raise StoreError("reserved must be non-negative")
        row = self._row(store_id, sku)
        return max(0, row["on_hand"] - reserved - row["safety"])

    def plan_replenishment(self, store_id, sku, idempotency_key):
        """Plan a DC-to-store shipment up to store capacity, nearest DC
        (shortest lead) first. Consumes DC stock. A shortfall is reported
        in the plan, never padded. Same key returns the original plan."""
        with self._lock:
            if idempotency_key in self.plans:
                return self.plans[idempotency_key]
            row = self._row(store_id, sku)
            want = max(0, row["max_level"] - row["on_hand"])
            lines, remaining = [], want
            for dc_id in sorted(self.dcs, key=lambda d: self._dc_lead[d]):
                if remaining == 0:
                    break
                take = min(remaining, self.dcs[dc_id].get(sku, 0))
                if take:
                    self.dcs[dc_id][sku] -= take
                    lines.append({"dc": dc_id, "qty": take,
                                  "lead_days": self._dc_lead[dc_id]})
                    remaining -= take
            self._seq += 1
            plan = {"plan_id": f"REPL-{self._seq:05d}", "store": store_id,
                    "sku": sku, "requested": want,
                    "planned": want - remaining, "shortfall": remaining,
                    "lines": lines}
            self.plans[idempotency_key] = plan
            self.events.append({"topic": "stores.replenishment_planned",
                                "seq": self._seq, **plan})
            return plan

    def receive_shipment(self, store_id, sku, qty):
        if not isinstance(qty, int) or isinstance(qty, bool) or qty <= 0:
            raise StoreError(f"qty must be a positive int, got {qty!r}")
        with self._lock:
            row = self._row(store_id, sku)
            row["on_hand"] += qty
            self._seq += 1
            self.events.append({"topic": "stores.shipment_received",
                                "seq": self._seq, "store": store_id,
                                "sku": sku, "qty": qty,
                                "on_hand": row["on_hand"]})
            return row["on_hand"]
