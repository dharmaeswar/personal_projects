"""Run the emerging-biopharma commercial analytics stage on its own.

Steps: generate synthetic syndicated-style sales data -> load into
SQLite -> validate/QA -> reconcile Python vs SQL aggregates -> compute
market share, growth and prescriber targets -> write Excel-ready CSVs
-> print the stakeholder summary section.
Exits non-zero if any reconciliation mismatch is found.

Kept separate from run_dashboard.py so the biopharma stage runs
standalone; it uses its own database file (biopharma.db).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from client_analytics import biopharma, ingest

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE, "biopharma.db")
OUT_DIR = os.path.join(BASE, "dashboards")


def main():
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    conn = ingest.open_db(DB_PATH)
    dataset = biopharma.generate()
    biopharma.load(conn, dataset)

    valid, exceptions = biopharma.validate_sales(conn)
    mismatches = biopharma.reconcile_python_vs_sql(conn, valid)
    if mismatches:
        print(f"RECONCILIATION FAILED: {len(mismatches)} mismatches", file=sys.stderr)
        for m in mismatches:
            print(" ", m, file=sys.stderr)
        return 1

    shares = biopharma.market_share(valid, dataset["products"])
    growth = biopharma.growth_by_product(valid)
    targets, decile_summary = biopharma.prescriber_targets(valid, dataset["hcps"])
    files = biopharma.export_biopharma(OUT_DIR, shares, growth, targets, exceptions)
    section = biopharma.summary_section(
        shares, growth, targets, decile_summary,
        len(valid), len(dataset["sales"]), exceptions, mismatches)
    with open(os.path.join(OUT_DIR, "biopharma_summary.txt"), "w") as f:
        f.write(section)
    print(section)
    print(f"Biopharma files written to {OUT_DIR}: {', '.join(files)}")
    print(f"Total valid sales: ${sum(r['total_sales'] for r in shares):,.2f}; "
          f"reconciliation mismatches: {len(mismatches)}.")
    print(f"Exceptions queued: {len(exceptions)}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
