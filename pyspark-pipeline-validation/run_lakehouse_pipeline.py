"""Run the medallion lakehouse ingest and write its report.

Usage: python run_lakehouse_pipeline.py
Writes lakehouse_tables/ (bronze/silver/gold Parquet + job_manifest.json)
and lakehouse_report.txt next to this script.
"""
from pathlib import Path

from spark_pipeline.lakehouse import render_lakehouse_report, run_lakehouse

if __name__ == "__main__":
    out_dir = Path(__file__).parent
    summary = run_lakehouse(out_dir)
    report = render_lakehouse_report(summary)
    (out_dir / "lakehouse_report.txt").write_text(report)
    print(report, end="")
