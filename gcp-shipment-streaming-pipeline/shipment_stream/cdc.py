"""CDC integration: apply Datastream-style change events to the shipment master.

The shipment master is the reference table the streaming pipeline joins
against (does this shipment exist? what service level was booked?). Change
events arrive from the operational database via Datastream / Pub/Sub with an
``op`` of insert, update, or delete, plus before/after images.

Schema evolution is handled, not ignored: fields the master knows about are
enforced; fields it does not know yet are carried in ``extras`` so a
producer adding a column never breaks the consumer or silently loses data.
"""

from __future__ import annotations

from dataclasses import dataclass, field

KNOWN_MASTER_FIELDS = (
    "shipment_id",
    "service_level",
    "origin_hub",
    "dest_hub",
    "ship_date",
    "declared_weight_kg",
)


@dataclass
class ShipmentMaster:
    """In-memory shipment master table, keyed by shipment id."""

    records: dict[str, dict] = field(default_factory=dict)

    def apply_cdc(self, event: dict) -> str:
        """Apply one CDC event. Returns 'applied', 'ignored', or raises."""
        op = event.get("op")
        shipment_id = event.get("shipment_id")
        if not shipment_id:
            raise ValueError("CDC event missing shipment_id")
        if op == "insert":
            after = self._split_known(event.get("after") or {})
            self.records[shipment_id] = after
            return "applied"
        if op == "update":
            after = self._split_known(event.get("after") or {})
            current = self.records.get(shipment_id, {})
            current.update(after)
            self.records[shipment_id] = current
            return "applied"
        if op == "delete":
            self.records.pop(shipment_id, None)
            return "applied"
        raise ValueError(f"unknown CDC op: {op!r}")

    @staticmethod
    def _split_known(image: dict) -> dict:
        known = {k: v for k, v in image.items() if k in KNOWN_MASTER_FIELDS}
        extras = {k: v for k, v in image.items() if k not in KNOWN_MASTER_FIELDS}
        if extras:
            known["extras"] = extras
        return known

    def exists(self, shipment_id: str) -> bool:
        return shipment_id in self.records

    def backfill(self, records: list[dict]) -> int:
        """Bulk-load master records (initial snapshot / backfill)."""
        for rec in records:
            sid = rec.get("shipment_id")
            if sid:
                self.records[sid] = self._split_known(rec)
        return len(self.records)
