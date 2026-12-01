#!/usr/bin/env python3
"""Run the bot-detection pipeline and write the report + dashboard."""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from botdetect import pipeline

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    report, _records = pipeline.run()
    with open(os.path.join(HERE, "detection_report.json"), "w") as f:
        json.dump(report, f, indent=2)
    pipeline.store_results(
        os.path.join(HERE, "detection_results.db"), _records, report
    )
    text = pipeline.dashboard_text(report)
    with open(os.path.join(HERE, "dashboard_summary.txt"), "w") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()
