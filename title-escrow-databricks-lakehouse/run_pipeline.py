"""End-to-end run: generate -> bronze -> silver -> gold -> serving.

Writes everything under ``out/`` next to this file and prints a short
summary. Run from the project root:

    .venv/bin/python run_pipeline.py
"""
from __future__ import annotations

import json
from pathlib import Path

from title_lakehouse import pipeline

ROOT = Path(__file__).resolve().parent


def main() -> dict:
    summary = pipeline.run_all(ROOT / "out")
    print(json.dumps(summary, indent=2, default=str))
    return summary


if __name__ == "__main__":
    main()
