"""Human-readable reconciliation report (plain text + dict summary)."""

from __future__ import annotations

from .reconcile import Reconciliation
from .validate import ValidationError


def build_report(rec: Reconciliation, errors: list[ValidationError]) -> dict:
    """Return a dict summary plus a printable text report."""
    summary = {
        "messages": rec.total_messages,
        "matched": len(rec.matched),
        "missing_in_ledger": len(rec.missing_in_ledger),
        "missing_in_file": len(rec.missing_in_file),
        "duplicates_in_file": len(rec.duplicates_in_file),
        "amount_mismatches": len(rec.amount_mismatches),
        "breaks": rec.break_count,
        "match_rate": round(rec.match_rate, 4),
        "validation_errors": len(errors),
    }
    lines = [
        "Payment file reconciliation report",
        f"  Messages in file:      {summary['messages']}",
        f"  Matched to ledger:     {summary['matched']} ({summary['match_rate']:.1%})",
        f"  Missing in ledger:     {summary['missing_in_ledger']}",
        f"  Missing in file:       {summary['missing_in_file']}",
        f"  Duplicates in file:    {summary['duplicates_in_file']}",
        f"  Amount mismatches:     {summary['amount_mismatches']}",
        f"  Total breaks:          {summary['breaks']}",
        f"  Validation errors:     {summary['validation_errors']}",
    ]
    for msg in rec.missing_in_ledger:
        lines.append(f"  BREAK missing-in-ledger: {msg.msg_id} {msg.currency} {msg.amount}")
    for row in rec.missing_in_file:
        lines.append(f"  BREAK missing-in-file: {row.reference} {row.currency} {row.amount}")
    for msg in rec.duplicates_in_file:
        lines.append(f"  BREAK duplicate-in-file: {msg.msg_id}")
    for msg, row in rec.amount_mismatches:
        lines.append(
            f"  BREAK amount-mismatch: {msg.msg_id} file {msg.currency} {msg.amount}"
            f" vs ledger {row.currency} {row.amount}"
        )
    for err in errors:
        lines.append(f"  VALIDATION {err}")
    summary["text"] = "\n".join(lines)
    return summary
