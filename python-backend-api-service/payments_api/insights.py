"""Deposits & Insights backend: member transactions, spending insights,
savings planner, sweepstakes entries, and feature flags.

Built for the Chime Software Engineer, Deposits & Insights role
(Greenhouse 8944925002): backend features over members' transactions and
spending data — Spending Insights, Planner, Sweepstakes — plus the
experiment flags the team runs features behind.

Pure Python, no external dependencies. All money is integer cents.
"""

from __future__ import annotations

import hashlib
import itertools
import math
import re
from dataclasses import dataclass, field


from .models import ValidationError
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MONTH_RE = re.compile(r"^\d{4}-\d{2}$")
MEMBER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")

CATEGORIES = {
    "groceries",
    "dining",
    "transport",
    "housing",
    "utilities",
    "entertainment",
    "shopping",
    "health",
    "subscriptions",
    "other",
}

# Sweepstakes rules: a deposit of at least $25 earns one entry per whole
# $100 deposited, capped at 10 entries per member per month.
SWEEPSTAKES_MIN_DEPOSIT_CENTS = 2_500
SWEEPSTAKES_CENTS_PER_ENTRY = 10_000
SWEEPSTAKES_MAX_ENTRIES_PER_MONTH = 10


def _check_member(member_id: object) -> str:
    if not isinstance(member_id, str) or not MEMBER_RE.match(member_id):
        raise ValidationError("member_id must be a non-empty id string")
    return member_id


def _check_month(month: object) -> str:
    if not isinstance(month, str) or not MONTH_RE.match(month):
        raise ValidationError("month must be YYYY-MM")
    year, mon = int(month[:4]), int(month[5:7])
    if mon < 1 or mon > 12:
        raise ValidationError("month must be YYYY-MM with month 01-12")
    return month


def _check_amount_cents(value: object, *, allow_zero: bool = False) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValidationError("amount_cents must be an integer number of cents")
    if value < 0 or (not allow_zero and value == 0):
        raise ValidationError("amount_cents must be a positive integer")
    return value


def validate_transaction(payload: dict) -> dict:
    """Validate a transaction payload. Returns a cleaned dict or raises."""
    if not isinstance(payload, dict):
        raise ValidationError("request body must be a JSON object")
    member_id = _check_member(payload.get("member_id"))
    kind = payload.get("kind")
    if kind not in ("deposit", "spending"):
        raise ValidationError("kind must be 'deposit' or 'spending'")
    amount_cents = _check_amount_cents(payload.get("amount_cents"))
    category = payload.get("category")
    if kind == "spending":
        if not isinstance(category, str) or category not in CATEGORIES:
            raise ValidationError(
                "category must be one of: " + ", ".join(sorted(CATEGORIES))
            )
    else:
        category = "deposit"
    posted_date = payload.get("posted_date")
    if not isinstance(posted_date, str) or not DATE_RE.match(posted_date):
        raise ValidationError("posted_date must be YYYY-MM-DD")
    return {
        "member_id": member_id,
        "kind": kind,
        "amount_cents": amount_cents,
        "category": category,
        "posted_date": posted_date,
    }


@dataclass
class Transaction:
    id: str
    member_id: str
    kind: str
    amount_cents: int
    category: str
    posted_date: str

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "member_id": self.member_id,
            "kind": self.kind,
            "amount_cents": self.amount_cents,
            "category": self.category,
            "posted_date": self.posted_date,
        }


@dataclass
class PlannerGoal:
    id: str
    member_id: str
    name: str
    target_cents: int
    current_cents: int = 0
    monthly_contribution_cents: int = 0

    @property
    def progress_pct(self) -> float:
        if self.target_cents <= 0:
            return 0.0
        return round(min(100.0, 100.0 * self.current_cents / self.target_cents), 2)

    @property
    def months_to_goal(self) -> int | None:
        remaining = self.target_cents - self.current_cents
        if remaining <= 0:
            return 0
        if self.monthly_contribution_cents <= 0:
            return None
        return math.ceil(remaining / self.monthly_contribution_cents)

    @property
    def status(self) -> str:
        if self.current_cents >= self.target_cents:
            return "funded"
        months = self.months_to_goal
        if months is None:
            return "needs_contribution"
        return "on_track" if months <= 12 else "needs_more"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "member_id": self.member_id,
            "name": self.name,
            "target_cents": self.target_cents,
            "current_cents": self.current_cents,
            "monthly_contribution_cents": self.monthly_contribution_cents,
            "progress_pct": self.progress_pct,
            "months_to_goal": self.months_to_goal,
            "status": self.status,
        }


def validate_goal(payload: dict) -> dict:
    """Validate a planner-goal payload. Returns a cleaned dict or raises."""
    if not isinstance(payload, dict):
        raise ValidationError("request body must be a JSON object")
    member_id = _check_member(payload.get("member_id"))
    name = payload.get("name")
    if not isinstance(name, str) or not name.strip() or len(name) > 120:
        raise ValidationError("name must be a non-empty string up to 120 chars")
    target_cents = _check_amount_cents(payload.get("target_cents"))
    monthly = payload.get("monthly_contribution_cents", 0)
    if not isinstance(monthly, int) or isinstance(monthly, bool) or monthly < 0:
        raise ValidationError("monthly_contribution_cents must be a non-negative integer")
    return {
        "member_id": member_id,
        "name": name.strip(),
        "target_cents": target_cents,
        "monthly_contribution_cents": monthly,
    }


def sweepstakes_entries_for_deposit(amount_cents: int) -> int:
    """Entries earned by one deposit: 1 per whole $100, min $25, cap 10."""
    if amount_cents < SWEEPSTAKES_MIN_DEPOSIT_CENTS:
        return 0
    return min(
        amount_cents // SWEEPSTAKES_CENTS_PER_ENTRY,
        SWEEPSTAKES_MAX_ENTRIES_PER_MONTH,
    )


class FeatureFlags:
    """Deterministic percentage-rollout flags: the same member always
    sees the same value for a flag, so an experiment is stable per member."""

    def __init__(self) -> None:
        self._rollouts: dict[str, int] = {}

    def set_flag(self, name: str, rollout_pct: int) -> None:
        if not isinstance(name, str) or not name.strip():
            raise ValidationError("flag name must be a non-empty string")
        if not isinstance(rollout_pct, int) or isinstance(rollout_pct, bool):
            raise ValidationError("rollout_pct must be an integer")
        if rollout_pct < 0 or rollout_pct > 100:
            raise ValidationError("rollout_pct must be between 0 and 100")
        self._rollouts[name.strip()] = rollout_pct

    def evaluate(self, name: str, member_id: str) -> bool:
        rollout = self._rollouts.get(name)
        if rollout is None:
            return False
        if rollout == 0:
            return False
        if rollout == 100:
            return True
        digest = hashlib.sha256(f"{name}:{member_id}".encode()).hexdigest()
        bucket = int(digest[:8], 16) % 100
        return bucket < rollout


class InsightsStore:
    """In-memory store for transactions, planner goals, sweepstakes
    entries, and feature flags. Thread-safe for the demo HTTP server."""

    def __init__(self) -> None:
        self._transactions: list[Transaction] = []
        self._goals: dict[str, PlannerGoal] = {}
        self._sweepstakes: dict[tuple[str, str], int] = {}
        self.flags = FeatureFlags()
        self._txn_ids = itertools.count(1)
        self._goal_ids = itertools.count(1)
        import threading

        self._lock = threading.Lock()

    def record_transaction(self, cleaned: dict) -> Transaction:
        with self._lock:
            txn = Transaction(
                id=f"txn_{next(self._txn_ids)}",
                member_id=cleaned["member_id"],
                kind=cleaned["kind"],
                amount_cents=cleaned["amount_cents"],
                category=cleaned["category"],
                posted_date=cleaned["posted_date"],
            )
            self._transactions.append(txn)
            return txn

    def spending_summary(self, member_id: str, month: str) -> dict:
        _check_member(member_id)
        _check_month(month)
        prior = _prior_month(month)
        by_category: dict[str, int] = {}
        total_spent = 0
        total_deposited = 0
        prior_spent = 0
        with self._lock:
            txns = [t for t in self._transactions if t.member_id == member_id]
        for txn in txns:
            txn_month = txn.posted_date[:7]
            if txn_month == month:
                if txn.kind == "spending":
                    total_spent += txn.amount_cents
                    by_category[txn.category] = (
                        by_category.get(txn.category, 0) + txn.amount_cents
                    )
                else:
                    total_deposited += txn.amount_cents
            elif txn_month == prior and txn.kind == "spending":
                prior_spent += txn.amount_cents
        breakdown = [
            {
                "category": cat,
                "total_cents": total,
                "share_pct": round(100.0 * total / total_spent, 2)
                if total_spent
                else 0.0,
            }
            for cat, total in sorted(
                by_category.items(), key=lambda kv: kv[1], reverse=True
            )
        ]
        if total_deposited > 0:
            savings_rate = round(
                100.0 * max(0, total_deposited - total_spent) / total_deposited, 2
            )
        else:
            savings_rate = 0.0
        mom_change = None
        if prior_spent > 0:
            mom_change = round(100.0 * (total_spent - prior_spent) / prior_spent, 2)
        return {
            "member_id": member_id,
            "month": month,
            "total_spent_cents": total_spent,
            "total_deposited_cents": total_deposited,
            "savings_rate_pct": savings_rate,
            "by_category": breakdown,
            "top_category": breakdown[0]["category"] if breakdown else None,
            "prior_month_spent_cents": prior_spent,
            "mom_change_pct": mom_change,
        }

    def create_goal(self, cleaned: dict) -> PlannerGoal:
        with self._lock:
            goal = PlannerGoal(
                id=f"goal_{next(self._goal_ids)}",
                member_id=cleaned["member_id"],
                name=cleaned["name"],
                target_cents=cleaned["target_cents"],
                monthly_contribution_cents=cleaned["monthly_contribution_cents"],
            )
            self._goals[goal.id] = goal
            return goal

    def get_goal(self, goal_id: str) -> PlannerGoal | None:
        return self._goals.get(goal_id)

    def contribute(self, goal_id: str, amount_cents: int) -> PlannerGoal | None:
        _check_amount_cents(amount_cents)
        with self._lock:
            goal = self._goals.get(goal_id)
            if goal is None:
                return None
            goal.current_cents = min(
                goal.target_cents, goal.current_cents + amount_cents
            )
            return goal

    def record_sweepstakes_deposit(
        self, member_id: str, amount_cents: int, month: str
    ) -> dict:
        _check_member(member_id)
        _check_amount_cents(amount_cents)
        _check_month(month)
        earned = sweepstakes_entries_for_deposit(amount_cents)
        with self._lock:
            key = (member_id, month)
            current = self._sweepstakes.get(key, 0)
            allowed = max(0, SWEEPSTAKES_MAX_ENTRIES_PER_MONTH - current)
            granted = min(earned, allowed)
            self._sweepstakes[key] = current + granted
            total = self._sweepstakes[key]
        return {
            "member_id": member_id,
            "month": month,
            "entries_earned": granted,
            "total_entries": total,
        }

    def sweepstakes_entries(self, member_id: str, month: str) -> dict:
        _check_member(member_id)
        _check_month(month)
        return {
            "member_id": member_id,
            "month": month,
            "total_entries": self._sweepstakes.get((member_id, month), 0),
        }


def _prior_month(month: str) -> str:
    year, mon = int(month[:4]), int(month[5:7])
    if mon == 1:
        return f"{year - 1}-12"
    return f"{year}-{mon - 1:02d}"
