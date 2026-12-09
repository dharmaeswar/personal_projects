"""Streaming runner: Autoloader-style micro-batches -> DLT expectations -> silver.

Writes lakehouse/silver_streaming (Parquet + CSV) and streaming_report.txt.
"""
import json
import os

import pandas as pd

from claims_platform.data import make_claims
from claims_platform.streaming import run_streaming

ROOT = os.path.dirname(os.path.abspath(__file__))


def main():
    claims = make_claims()
    silver, report = run_streaming(claims)
    out_dir = os.path.join(ROOT, "lakehouse", "silver_streaming")
    os.makedirs(out_dir, exist_ok=True)
    silver.to_parquet(os.path.join(out_dir, "data.parquet"), index=False)
    silver.to_csv(os.path.join(out_dir, "data.csv"), index=False)
    lines = [
        "Databricks Claims Data Platform — streaming run (Autoloader + DLT + watermark)",
        f"raw rows: {report['raw_rows']} in {report['batches']} micro-batches "
        f"(batch size {report['batch_size']})",
        f"silver rows: {report['silver_rows']} "
        f"(unique claim_ids {report['unique_claim_ids']}, "
        f"reconciliation {'PASS' if report['reconciliation'] else 'FAIL'})",
        f"dropped rows: {report['dropped_rows']} {report['dropped_by_expectation']}",
        f"failed batches (expect_or_fail): {len(report['failed_batches'])} "
        f"{report['failed_batches']}",
        f"late rows dropped by watermark ({report['watermark_days']} days): "
        f"{report['late_rows_dropped']}",
        f"total paid (silver): ${report['total_paid']:,.2f}",
        "All data synthetic and seeded (seed 42). Runs locally with pandas; "
        "no Spark cluster or Databricks workspace was used.",
    ]
    with open(os.path.join(ROOT, "streaming_report.txt"), "w") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
