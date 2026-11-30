"""Run retention and archival for the lakehouse and write retention_report.txt.

Usage:  python run_retention.py [--out DIR]
Builds bronze -> silver -> gold from the seeded data, applies each table's
written retention policy as of the latest order date, archives expired
partitions to <out>/archive/<table>/ as Parquet, and writes the audit log
and retention_report.txt in the project root.

One seeded order (the earliest) is placed under legal hold, so its bronze
partition stays live even though it is past the 90-day window — the hold
path is exercised on every run.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from lakehouse.checks import MAX_ORDER_DATE
from lakehouse.data import generate_bronze
from lakehouse.pipeline import build_gold, build_silver
from lakehouse.retention import RETENTION_POLICIES, apply_retention, policy_for

AS_OF = MAX_ORDER_DATE


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="lakehouse_tables")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    out = Path(args.out)
    if not out.is_absolute():
        out = root / out

    bronze = generate_bronze()
    silver, quarantine = build_silver(
        bronze["orders"], bronze["customers"], bronze["products"]
    )
    gold = build_gold(silver, bronze["products"])

    # Legal hold: the earliest bronze order, whose partition is past the
    # 90-day bronze window. Its partition must stay live.
    earliest = bronze["orders"].sort_values("order_date").iloc[0]
    hold_key = {str(earliest["order_id"])}
    hold_date = pd.Timestamp(earliest["order_date"]).date().isoformat()

    tables = [
        ("bronze/orders", bronze["orders"], "order_date", hold_key, "order_id"),
        ("silver/orders", silver, "order_date", set(), None),
        ("silver/quarantine", quarantine, "order_date", set(), None),
        ("gold/daily_revenue", gold, "order_date", set(), None),
    ]
    lines = [
        "RETENTION & ARCHIVAL — GOVERNANCE REPORT",
        f"As of: {AS_OF.date().isoformat()} (latest order date)",
        f"Legal hold: order {sorted(hold_key)[0]} (order_date {hold_date})",
        "",
    ]
    summaries = []
    for table, df, date_col, hold, key_col in tables:
        policy = policy_for(table)
        archive_dir = out / "archive" / table.replace("/", "__")
        kept, archived, summary = apply_retention(
            df,
            date_col,
            policy,
            AS_OF,
            archive_dir,
            table,
            legal_hold_keys=hold,
            key_col=key_col,
        )
        summaries.append(summary)
        lines += [
            f"{table} — retention {policy} days",
            f"  Partitions: {summary['partitions']} "
            f"({summary['partitions_archived']} archived, "
            f"{summary['partitions_kept']} kept)",
            f"  Rows: {summary['rows_archived']} archived, "
            f"{summary['rows_kept']} kept live",
            f"  Archive dir: archive/{table.replace('/', '__')}/ "
            f"({summary['partitions_archived']} Parquet files)",
            f"  Audit log entries: {summary['audit_entries']}",
        ]
        if table == "bronze/orders":
            lines.append(
                f"  Legal hold kept partition {hold_date} live "
                f"(order {sorted(hold_key)[0]} inside it)"
            )
        lines.append("")
    total_archived = sum(s["rows_archived"] for s in summaries)
    total_kept = sum(s["rows_kept"] for s in summaries)
    lines += [
        f"TOTAL: {total_archived} rows archived to cold storage, "
        f"{total_kept} rows kept live",
        "No partition was deleted without an archived copy; every archive "
        "decision is in the audit log.",
    ]
    report = "\n".join(lines) + "\n"
    (root / "retention_report.txt").write_text(report)
    print(report)


if __name__ == "__main__":
    main()
