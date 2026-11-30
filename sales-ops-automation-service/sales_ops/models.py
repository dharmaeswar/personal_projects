"""Domain models for the sales-operations automation service.

All data is synthetic. Accounts, opportunities and quotes here model the
records a sales-operations team keeps on its CRM platform; nothing here
touches a real CRM, a real customer, or a real company.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

STAGES = (
    "prospecting",
    "qualification",
    "proposal",
    "negotiation",
    "closed_won",
    "closed_lost",
)
TERMINAL_STAGES = ("closed_won", "closed_lost")
SEGMENTS = ("smb", "midmarket", "enterprise")
QUOTE_STATUSES = ("draft", "validated", "sent", "accepted", "rejected")
TASK_STATUSES = ("open", "in_progress", "done", "blocked")

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def to_decimal(value) -> Decimal:
    """Parse a money value exactly; floats are rejected so cents never drift."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, str):
        try:
            return Decimal(value)
        except InvalidOperation:
            raise ValueError(f"not a valid money amount: {value!r}")
    raise ValueError(f"not a valid money amount: {value!r}")


def require_text(value, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value.strip()


@dataclass
class Account:
    id: str
    name: str
    industry: str
    state: str
    segment: str
    owner_email: str

    def __post_init__(self):
        self.name = require_text(self.name, "account name")
        self.industry = require_text(self.industry, "industry")
        self.state = require_text(self.state, "state")
        if self.segment not in SEGMENTS:
            raise ValueError(f"segment must be one of {SEGMENTS}, got {self.segment!r}")
        if not _EMAIL_RE.match(self.owner_email or ""):
            raise ValueError(f"owner_email is not a valid email: {self.owner_email!r}")


@dataclass
class Opportunity:
    id: str
    account_id: str
    name: str
    stage: str
    amount: Decimal
    close_date: str  # YYYY-MM-DD
    owner_email: str

    def __post_init__(self):
        self.name = require_text(self.name, "opportunity name")
        self.account_id = require_text(self.account_id, "account_id")
        if self.stage not in STAGES:
            raise ValueError(f"stage must be one of {STAGES}, got {self.stage!r}")
        self.amount = to_decimal(self.amount)
        if self.amount < 0:
            raise ValueError("opportunity amount cannot be negative")
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", self.close_date or ""):
            raise ValueError(f"close_date must be YYYY-MM-DD, got {self.close_date!r}")
        if not _EMAIL_RE.match(self.owner_email or ""):
            raise ValueError(f"owner_email is not a valid email: {self.owner_email!r}")


@dataclass
class QuoteLine:
    description: str
    quantity: int
    unit_price: Decimal

    def __post_init__(self):
        self.description = require_text(self.description, "line description")
        if not isinstance(self.quantity, int) or self.quantity <= 0:
            raise ValueError("line quantity must be a positive integer")
        self.unit_price = to_decimal(self.unit_price)
        if self.unit_price < 0:
            raise ValueError("line unit_price cannot be negative")

    @property
    def line_total(self) -> Decimal:
        return self.unit_price * self.quantity


@dataclass
class Quote:
    id: str
    opportunity_id: str
    lines: list = field(default_factory=list)
    status: str = "draft"
    total: Decimal = Decimal("0")

    def __post_init__(self):
        self.opportunity_id = require_text(self.opportunity_id, "opportunity_id")
        if not self.lines:
            raise ValueError("a quote needs at least one line")
        if self.status not in QUOTE_STATUSES:
            raise ValueError(f"status must be one of {QUOTE_STATUSES}, got {self.status!r}")
        self.total = sum((line.line_total for line in self.lines), Decimal("0"))

    def recomputed_total(self) -> Decimal:
        """Recompute the total from the lines; the validation gate compares this."""
        return sum((line.line_total for line in self.lines), Decimal("0"))


@dataclass
class WorkflowTask:
    id: str
    opportunity_id: str
    kind: str
    title: str
    status: str = "open"
    assignee_email: str = ""

    def __post_init__(self):
        self.opportunity_id = require_text(self.opportunity_id, "opportunity_id")
        self.kind = require_text(self.kind, "task kind")
        self.title = require_text(self.title, "task title")
        if self.status not in TASK_STATUSES:
            raise ValueError(f"status must be one of {TASK_STATUSES}, got {self.status!r}")
        if self.assignee_email and not _EMAIL_RE.match(self.assignee_email):
            raise ValueError(f"assignee_email is not valid: {self.assignee_email!r}")
