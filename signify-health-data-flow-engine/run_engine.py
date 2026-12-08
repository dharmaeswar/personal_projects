"""Demo entry point: run the full data-flow engine over seeded data."""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dataflow import pipeline


def main():
    data_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
    manifest = pipeline.run(data_dir)
    print(json.dumps(manifest, indent=2, default=str))


if __name__ == "__main__":
    main()
