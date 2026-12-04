"""Order tracking: a strict status state machine plus an in-memory event
broker modelling enterprise messaging (one topic, many subscribers).

Every status change publishes an event; subscribers (the guest tracker,
the restaurant dashboard, the driver app) all read the same ordered log,
so nobody can see a stale or skipped state.
"""
from dataclasses import dataclass, field

STATUSES = ("CREATED", "QUOTED", "ASSIGNED", "PICKED_UP", "EN_ROUTE",
            "DELIVERED", "CANCELLED")

# Allowed next statuses for each current status.
TRANSITIONS = {
    "CREATED": {"QUOTED", "CANCELLED"},
    "QUOTED": {"ASSIGNED", "CANCELLED"},
    "ASSIGNED": {"PICKED_UP", "CANCELLED"},
    "PICKED_UP": {"EN_ROUTE"},
    "EN_ROUTE": {"DELIVERED"},
    "DELIVERED": set(),
    "CANCELLED": set(),
}


@dataclass
class OrderEvent:
    seq: int
    order_id: str
    event_type: str  # e.g. "ORDER_QUOTED", "DRIVER_ASSIGNED"
    status: str
    detail: str = ""


class EventBroker:
    """Append-only event log with per-topic subscribers."""

    def __init__(self):
        self._events: list = []
        self._subscribers: dict = {}

    def subscribe(self, topic: str, handler) -> None:
        self._subscribers.setdefault(topic, []).append(handler)

    def publish(self, topic: str, event: OrderEvent) -> OrderEvent:
        self._events.append(event)
        for handler in self._subscribers.get(topic, []):
            handler(event)
        return event

    def events_for(self, order_id: str) -> list:
        return [e for e in self._events if e.order_id == order_id]

    def all_events(self) -> list:
        return list(self._events)


def advance_status(current: str, target: str) -> str:
    """Move an order to the next status; raises ValueError on a bad jump."""
    if current not in TRANSITIONS:
        raise ValueError(f"unknown status: {current}")
    if target not in TRANSITIONS[current]:
        raise ValueError(f"cannot move order from {current} to {target}")
    return target
