"""Demo: governed laboratory data platform (IQVIA Software/Data Architect 2).

Provisions a proof-of-concept environment: seeded LTMS + LabMatrix lab
results flow through the canonical model, a quarantine gate, and two
mart builds (ETL in Python, ELT in SQL), with lineage, an append-only
audit log, and a Python-vs-SQL reconciliation. No network, no real IQVIA
system or patient data -- everything is synthetic and seeded.

Usage: python run_lab_demo.py
Outputs: lab_outputs/{lineage.json, audit.jsonl, summary.txt,
mart_summary.csv} plus lab_demo.db (SQLite marts) in this directory.
"""
from __future__ import annotations

import os

from data_platform.lab import provision_demo_environment

HERE = os.path.dirname(os.path.abspath(__file__))


def main() -> dict:
    summary = provision_demo_environment(
        db_path=os.path.join(HERE, "lab_demo.db"),
        output_dir=os.path.join(HERE, "lab_outputs"),
    )
    print("Lab Data Platform — proof-of-concept run")
    print(f"run_id: {summary['run_id']}")
    print(f"specimens: {summary['specimens']}")
    print(f"valid results: {summary['valid_results']}")
    print(f"quarantined rows: {summary['quarantined']}")
    print(f"fact_lab_result rows: {summary['fact_rows']}")
    print("reconciliation mismatches: "
          f"{summary['reconciliation_mismatches']}")
    print(f"ETL marts == ELT marts: {summary['etl_equals_elt']}")
    for row in summary["mart_summary"]:
        print(f"  {row['test_code']:6s} n={row['n']:2d} "
              f"mean={row['mean']:7.2f} out_of_range={row['out_of_range']}")
    return summary


if __name__ == "__main__":
    main()
