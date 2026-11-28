#!/usr/bin/env python3
"""CLI entry point: run driver fraud-signal analytics and write the report.

Usage:
    python run_driver_signals.py [--output driver_fraud_signals_report.txt]
                                 [--bi-csv driver_fraud_signals_bi_summary.csv]
"""

from __future__ import annotations

import argparse

from fraud_validation.driver_fraud_signals import (
    bi_summary_table,
    build_driver_signals_section,
    cleanse_activity,
    generate_driver_activity,
    profile_data_quality,
    signal_fraud_rates,
    validate_activity,
)


def run_driver_signals(output: str, bi_csv: str) -> str:
    """Generate, profile, cleanse, validate and analyse driver activity."""
    raw = generate_driver_activity()
    profile = profile_data_quality(raw)
    clean, fixes = cleanse_activity(raw)
    validation = validate_activity(clean)
    signals = signal_fraud_rates(clean)
    bi_table = bi_summary_table(clean)
    section = build_driver_signals_section(
        profile, fixes, validation, signals, bi_table,
        n_raw=len(raw), n_clean=len(clean),
    )
    with open(output, "w", encoding="utf-8") as fh:
        fh.write(section)
    bi_table.to_csv(bi_csv, index=False)
    return section


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run driver fraud-signal analytics."
    )
    parser.add_argument(
        "--output", default="driver_fraud_signals_report.txt",
        help="Path for the written report.",
    )
    parser.add_argument(
        "--bi-csv", default="driver_fraud_signals_bi_summary.csv",
        help="Path for the BI summary CSV.",
    )
    args = parser.parse_args()
    report = run_driver_signals(args.output, args.bi_csv)
    print(report)
    print(f"Report written to {args.output}")
    print(f"BI summary written to {args.bi_csv}")


if __name__ == "__main__":
    main()
