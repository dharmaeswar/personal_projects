"""Demo run: ingest the seeded telemetry, run control cycles, print a report.

Usage: python3 run_demo.py
"""

import json
import os

from bas_controller.service import BASService
from bas_controller.telemetry import Reading

BASE = os.path.dirname(os.path.abspath(__file__))


def main() -> None:
    service = BASService(os.path.join(BASE, "data", "zones.json"))
    with open(os.path.join(BASE, "data", "telemetry_seed.json"), encoding="utf-8") as fh:
        seed = json.load(fh)
    for item in seed["readings"]:
        result = service.ingest_reading(Reading(**item))
        print(item["zone_id"], item["ts"], "->", result.get("command", result))
    report = service.daily_report()
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
