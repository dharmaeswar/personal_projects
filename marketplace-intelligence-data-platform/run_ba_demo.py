"""CLI entry point: run the Business Analytics module on the seeded
weekly marketplace data and write ba_report.json next to this file.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from marketintel.business_analytics import business_analytics_report  # noqa: E402

BASE = Path(__file__).resolve().parent


def main():
    report = business_analytics_report()
    (BASE / "ba_report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
