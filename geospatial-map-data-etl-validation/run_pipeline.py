#!/usr/bin/env python3
"""Run the geospatial map-data ETL pipeline and print the QA summary."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mapdata.pipeline import run

if __name__ == "__main__":
    out_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "out")
    summary = run(out_dir)
    print(json.dumps(summary, indent=2))
