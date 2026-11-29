"""Ticket model and intake validation for the support automation platform.

All tickets, customers, and agents here are synthetic demo data. Nothing
describes a real Zendesk instance, real customers, or real support traffic.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum


class Priority(str, Enum):
    URGENT = "urgent"
    HIGH = "high"
    NORMAL = "normal"
    LOW = "low"


class Status(str, Enum):
    NEW = "new"
    OPEN = "open"
    PENDING = "pending"
    ON_HOLD = "on_hold"
    SOLVED = "solved"
    CLOSED = "closed"


class Channel(str, Enum):
    WEB = "web"
    EMAIL = "email"
    CHAT = "chat"
    SLACK = "slack"
    PHONE = "phone"


# Statuses a ticket may move to from each current status. Closed is terminal:
# a closed ticket is reopened as a new ticket, never mutated back to open.
ALLOWED_TRANSITIONS = {
    Status.NEW: {Status.OPEN, Status.PENDING, Status.SOLVED},
    Status.OPEN: {Status.PENDING, Status.ON_HOLD, Status.SOLVED},
    Status.PENDING: {Status.OPEN, Status.ON_HOLD, Status.SOLVED},
    Status.ON_HOLD: {Status.OPEN, Status.SOLVED},
    Status.SOLVED: {Status.CLOSED, Status.OPEN},
    Status.CLOSED: set(),
}

REQUIRED_FIELDS = ("subject", "requester_email", "product_area")


@dataclass
class Ticket:
    id: int
    subject: str
    requester_email: str
    product_area: str
    priority: Priority = Priority.NORMAL
    status: Status = Status.NEW
    channel: Channel = Channel.WEB
    assignee: str | None = None
    group: str | None = None
    tags: list[str] = field(default_factory=list)
    custom_fields: dict[str, str] = field(default_factory=dict)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    history: list[str] = field(default_factory=list)

    def transition(self, new_status: Status, actor: str) -> None:
        """Move the ticket to a new status, enforcing the transition table."""
        if new_status not in ALLOWED_TRANSITIONS[self.status]:
            raise ValueError(
                f"illegal transition {self.status.value} -> {new_status.value} "
                f"for ticket {self.id}"
            )
        self.history.append(
            f"{actor}: {self.status.value} -> {new_status.value} "
            f"at {datetime.now(timezone.utc).isoformat()}"
        )
        self.status = new_status

    def add_tag(self, tag: str) -> None:
        if tag not in self.tags:
            self.tags.append(tag)


def validate_intake(payload: dict) -> list[str]:
    """Return a list of intake problems; empty means the payload is valid."""
    problems: list[str] = []
    for name in REQUIRED_FIELDS:
        if not str(payload.get(name, "")).strip():
            problems.append(f"missing required field: {name}")
    email = str(payload.get("requester_email", ""))
    if email and ("@" not in email or "." not in email.rsplit("@", 1)[-1]):
        problems.append("requester_email is not a valid email address")
    priority = payload.get("priority")
    if priority is not None and priority not in {p.value for p in Priority}:
        problems.append(f"unknown priority: {priority}")
    channel = payload.get("channel")
    if channel is not None and channel not in {c.value for c in Channel}:
        problems.append(f"unknown channel: {channel}")
    subject = str(payload.get("subject", ""))
    if len(subject) > 200:
        problems.append("subject exceeds 200 characters")
    return problems


class TicketStore:
    """In-memory ticket store with sequential ids (demo stand-in for Zendesk)."""

    def __init__(self) -> None:
        self._tickets: dict[int, Ticket] = {}
        self._next_id = 1

    def create(self, payload: dict) -> Ticket:
        problems = validate_intake(payload)
        if problems:
            raise ValueError("; ".join(problems))
        ticket = Ticket(
            id=self._next_id,
            subject=str(payload["subject"]).strip(),
            requester_email=str(payload["requester_email"]).strip(),
            product_area=str(payload["product_area"]).strip(),
            priority=Priority(payload.get("priority", "normal")),
            channel=Channel(payload.get("channel", "web")),
            tags=list(payload.get("tags", [])),
            custom_fields=dict(payload.get("custom_fields", {})),
        )
        self._tickets[ticket.id] = ticket
        self._next_id += 1
        return ticket

    def get(self, ticket_id: int) -> Ticket:
        return self._tickets[ticket_id]

    def all(self) -> list[Ticket]:
        return sorted(self._tickets.values(), key=lambda t: t.id)

    def by_status(self, status: Status) -> list[Ticket]:
        return [t for t in self.all() if t.status == status]

    def by_assignee(self, assignee: str) -> list[Ticket]:
        return [t for t in self.all() if t.assignee == assignee]
