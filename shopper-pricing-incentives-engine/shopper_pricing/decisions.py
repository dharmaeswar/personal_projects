"""Idempotent pricing decisions.

A pricing decision must be replay-safe: the same order evaluated
twice (a retry, a duplicate event) must return the same pay, not pay
twice. The decision id is a SHA-256 of the canonical inputs, so the
same inputs always map to the same id and the same stored result.
Different inputs give a different id and a fresh decision.
"""
import hashlib
import json
from dataclasses import dataclass
from decimal import Decimal

from .pay import calculate_shopper_pay


def decision_id(order_id, miles, items, boost) -> str:
    canonical = json.dumps(
        {"order_id": order_id, "miles": str(miles), "items": items,
         "boost": str(Decimal(str(boost)))},
        sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]


@dataclass
class DecisionStore:
    _store: dict = None

    def __post_init__(self):
        if self._store is None:
            self._store = {}

    def get(self, did):
        return self._store.get(did)

    def put(self, did, breakdown):
        self._store[did] = breakdown
        return breakdown

    def __len__(self):
        return len(self._store)


def make_decision(store, order_id, miles, items, boost=Decimal("0")):
    """Calculate pay once per decision id; replays return the stored result."""
    did = decision_id(order_id, miles, items, boost)
    existing = store.get(did)
    if existing is not None:
        return did, existing, True
    breakdown = calculate_shopper_pay(order_id, miles, items, boost)
    store.put(did, breakdown)
    return did, breakdown, False
