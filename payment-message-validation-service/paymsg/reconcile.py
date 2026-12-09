"""Reconciliation: match a file of validated messages to a ledger extract.

A message matches a ledger row when reference, currency and amount all
agree. The result separates clean matches from the four break types a
file-transfer operations team actually chases: messages missing from the
ledger, ledger rows missing from the file, duplicates inside the file,
and amount mismatches on the same reference.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from .parse import Message


@dataclass
class LedgerRow:
    reference: str
    currency: str
    amount: Decimal
    value_date: str = ""
    status: str = ""


@dataclass
class Reconciliation:
    matched: list = field(default_factory=list)          # (Message, LedgerRow)
    missing_in_ledger: list = field(default_factory=list)  # Message, no ledger row
    missing_in_file: list = field(default_factory=list)    # LedgerRow, no message
    duplicates_in_file: list = field(default_factory=list)  # Message, id seen before
    amount_mismatches: list = field(default_factory=list)  # (Message, LedgerRow)

    @property
    def total_messages(self) -> int:
        return (len(self.matched) + len(self.missing_in_ledger)
                + len(self.duplicates_in_file) + len(self.amount_mismatches))

    @property
    def break_count(self) -> int:
        return (len(self.missing_in_ledger) + len(self.missing_in_file)
                + len(self.duplicates_in_file) + len(self.amount_mismatches))

    @property
    def match_rate(self) -> float:
        total = self.total_messages
        return len(self.matched) / total if total else 0.0


def reconcile(messages: list[Message], ledger: list[LedgerRow]) -> Reconciliation:
    """Reconcile messages against ledger rows by reference + currency."""
    result = Reconciliation()
    by_ref: dict[str, list[LedgerRow]] = {}
    for row in ledger:
        by_ref.setdefault(row.reference, []).append(row)

    seen_ids: set = set()
    used_rows: set = set()
    for msg in messages:
        if msg.msg_id in seen_ids:
            result.duplicates_in_file.append(msg)
            continue
        seen_ids.add(msg.msg_id)
        candidates = [r for r in by_ref.get(msg.msg_id, []) if id(r) not in used_rows]
        if not candidates:
            result.missing_in_ledger.append(msg)
            continue
        row = candidates[0]
        if row.currency != msg.currency or row.amount != msg.amount:
            result.amount_mismatches.append((msg, row))
        else:
            result.matched.append((msg, row))
        used_rows.add(id(row))

    for row in ledger:
        if id(row) not in used_rows:
            result.missing_in_file.append(row)
    return result


def control_sum(messages: list[Message]) -> dict[str, Decimal]:
    """Sum amounts per currency — the file's control total, for the header check."""
    totals: dict[str, Decimal] = {}
    for msg in messages:
        if msg.amount is not None and msg.currency:
            totals[msg.currency] = totals.get(msg.currency, Decimal("0")) + msg.amount
    return totals
