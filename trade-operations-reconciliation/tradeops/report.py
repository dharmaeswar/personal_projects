"""Operations report: the morning dashboard for the trade-ops desk."""

from __future__ import annotations

from collections import Counter
from datetime import date
from decimal import Decimal

from .automation import OpsTask
from .models import Trade, age_bucket, cash_projection
from .reconcile import ReconciliationResult


def build_report(trades: list[Trade],
                 exec_result: ReconciliationResult,
                 settle_result: ReconciliationResult,
                 tasks: list[OpsTask],
                 as_of: date) -> str:
    """Render the daily trade-operations report as plain text."""
    total = len(trades)
    settled = len(settle_result.matched)
    rate = settled / total if total else 1.0
    kinds = Counter(b.kind for b in
                    exec_result.breaks + settle_result.breaks
                    if not b.resolved)
    ageing = Counter(age_bucket(t.trade_date, as_of)
                     for t in trades
                     if t.trade_id not in set(settle_result.matched))
    projection = cash_projection(
        [t for t in trades if t.trade_id not in set(settle_result.matched)])
    lines = [
        "TRADE OPERATIONS — DAILY REPORT",
        f"As of {as_of.isoformat()}",
        "",
        f"Trades processed: {total}",
        f"Executions matched: {len(exec_result.matched)}",
        f"Settlements matched: {settled}",
        f"Settlement rate: {rate:.1%}",
        f"Open breaks: {sum(kinds.values())}",
        "",
        "Breaks by kind:",
    ]
    for kind, count in sorted(kinds.items()):
        lines.append(f"  {kind}: {count}")
    lines += ["", "Unsettled trades by age:"]
    for bucket in ("0-1d", "2-3d", "4+d"):
        lines.append(f"  {bucket}: {ageing.get(bucket, 0)}")
    lines += ["", "Cash due on unsettled trades (buys negative):"]
    for day in sorted(projection):
        lines.append(f"  {day}: {projection[day]}")
    lines += ["", f"Ops queue: {len(tasks)} tasks"]
    for task in tasks:
        lines.append(f"  [{task.priority}] {task.trade_id} "
                     f"{task.kind} — {task.summary}")
    return "\n".join(lines) + "\n"
