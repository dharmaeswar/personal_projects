"""Action library (Postgres action-library table, modelled in memory).

The NBA platform keeps its action library in Postgres: each action a
member can be offered, the journey it belongs to, the channel it is
delivered on, and a cooldown so the same member is not nudged with the
same action over and over. This module models that table plus the
delivery history it is checked against.

Cooldowns are the reliability control: a decision that would repeat an
action inside its cooldown is skipped and the next-ranked rule's
action is tried instead, so members never get spammed by a loop.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .context_layers import ACTIONS

# Channel + cooldown per action, seeded to match the catalogue in
# context_layers.py. Cooldowns are business policy, not measured data.
_CHANNELS = {
    "action-01": "app",
    "action-02": "app",
    "action-03": "web",
    "action-04": "app",
    "action-05": "agent",
    "action-06": "outbound",
    "action-07": "web",
    "action-08": "web",
}

_COOLDOWNS_DAYS = {
    "action-01": 30,
    "action-02": 14,
    "action-03": 30,
    "action-04": 7,
    "action-05": 3,
    "action-06": 90,
    "action-07": 60,
    "action-08": 14,
}


@dataclass(frozen=True)
class Action:
    """One row of the action library."""

    action_id: str
    name: str
    journey: str
    channel: str
    cooldown_days: int
    active: bool = True

    def to_dict(self) -> dict:
        return {
            "action_id": self.action_id,
            "name": self.name,
            "journey": self.journey,
            "channel": self.channel,
            "cooldown_days": self.cooldown_days,
            "active": self.active,
        }


class ActionLibrary:
    """The seeded action library, looked up by action id."""

    def __init__(self, actions: list[Action] | None = None):
        if actions is not None:
            self._actions = {a.action_id: a for a in actions}
        else:
            self._actions = {
                a["action_id"]: Action(
                    action_id=a["action_id"],
                    name=a["name"],
                    journey=a["journey"],
                    channel=_CHANNELS[a["action_id"]],
                    cooldown_days=_COOLDOWNS_DAYS[a["action_id"]],
                )
                for a in ACTIONS
            }

    def get(self, action_id: str) -> Action | None:
        return self._actions.get(action_id)

    def active_actions(self) -> list[Action]:
        return [a for a in self._actions.values() if a.active]

    def to_dict(self) -> list[dict]:
        return [a.to_dict() for a in self._actions.values()]


@dataclass
class DeliveryRecord:
    """One delivered action, for cooldown checks and audit."""

    member_id: str
    action_id: str
    delivered_at: datetime

    def to_dict(self) -> dict:
        return {
            "member_id": self.member_id,
            "action_id": self.action_id,
            "delivered_at": self.delivered_at.isoformat(),
        }


class DecisionHistory:
    """Append-only delivery history, keyed by member + action."""

    def __init__(self):
        self._deliveries: list[DeliveryRecord] = []

    def record(self, member_id: str, action_id: str, delivered_at: datetime) -> None:
        self._deliveries.append(
            DeliveryRecord(member_id=member_id, action_id=action_id, delivered_at=delivered_at)
        )

    def last_delivery(self, member_id: str, action_id: str) -> datetime | None:
        stamps = [
            d.delivered_at
            for d in self._deliveries
            if d.member_id == member_id and d.action_id == action_id
        ]
        return max(stamps) if stamps else None

    def eligible(self, action: Action, member_id: str, as_of: datetime) -> bool:
        """True when the action is active and outside its cooldown."""
        if not action.active:
            return False
        last = self.last_delivery(member_id, action.action_id)
        if last is None:
            return True
        return as_of - last >= timedelta(days=action.cooldown_days)

    def deliveries(self) -> list[DeliveryRecord]:
        return list(self._deliveries)
