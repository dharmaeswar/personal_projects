"""Run the detection pipeline and print the report summary.

Usage:
    python run_detection.py            # writes detection_report.json + detection_results.db
    python -m pytest -q                # 20 tests
"""
from __future__ import annotations

import json

from detection_engine.pipeline import run

if __name__ == "__main__":
    report = run()
    print(f"events: {report['events_generated']} generated, "
          f"{report['events_stored']} stored, "
          f"{report['events_quarantined']} quarantined")
    print(f"findings: {report['findings']} "
          f"({report['findings_by_rule']})")
    print(f"actions: {len(report['actions'])} "
          f"({sum(1 for a in report['actions'] if a['status'] == 'executed')} executed, "
          f"{sum(1 for a in report['actions'] if a['status'] == 'held_for_approval')} held)")
    print(f"emulation: {'all passed' if report['emulation_all_passed'] else 'GAPS FOUND'}")
    print("report: detection_report.json, db: detection_results.db")
