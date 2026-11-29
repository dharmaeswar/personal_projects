"""CLI entry point: run the strategic-intelligence scan on the seeded
signal feed and write intel_scan_report.json next to this file.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from marketintel.signals import run_scan  # noqa: E402

BASE = Path(__file__).resolve().parent


def main():
    report = run_scan()
    (BASE / "intel_scan_report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report["brief"], indent=2))
    print(json.dumps(report["coverage"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
