"""Run the full pipeline end to end and print the report."""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from genai_pipeline.pipeline import run_pipeline

if __name__ == "__main__":
    base = os.path.dirname(os.path.abspath(__file__))
    manifest = run_pipeline(base)
    print(json.dumps(manifest, indent=2))
    with open(os.path.join(base, "output", "analytics_report.txt")) as fh:
        print(fh.read())
