#!/usr/bin/env python3
"""Seeded demo: run the MVR screening pipeline for three drivers.

Usage:
    python run_pipeline.py [--json] [--order ORDER_ID] [--license LICENSE]
"""

from __future__ import annotations

import argparse
import json
from datetime import date

from mvr_records.pipeline import ScreeningPipeline
from mvr_records.providers import seeded_providers
from mvr_records.report import build_report, render_json, render_text

DEMO_ORDERS = [
    ("ORD-1001", "NY1234567", "Alice Johnson"),
    ("ORD-1002", "CA9876543", "Bob Martinez"),
    ("ORD-1003", "TX5551212", "Carol Lee"),
]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--order", default=None)
    parser.add_argument("--license", default=None)
    parser.add_argument("--scenario", default=None,
                        help="JSON file with {\"orders\": [[id, license, name], ...]}")
    args = parser.parse_args()

    pipeline = ScreeningPipeline(seeded_providers(), today=date(2026, 12, 7))
    orders = DEMO_ORDERS
    if args.scenario:
        with open(args.scenario) as fh:
            orders = [tuple(o) for o in json.load(fh)["orders"]]
    elif args.order and args.license:
        orders = [(args.order, args.license, "Demo Driver")]
    reports = []
    for order_id, license_number, driver_name in orders:
        result = pipeline.run_order(order_id, license_number, driver_name)
        reports.append(build_report(result))
    if args.json:
        print(json.dumps(reports, indent=2))
    else:
        for report in reports:
            print(render_text(report))
            print()


if __name__ == "__main__":
    main()
