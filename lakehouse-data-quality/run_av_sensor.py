"""Demo runner: AV sensor-data lakehouse end to end.

Ingests two synthetic multimodal sensor recordings, builds silver and
gold, commits a gold snapshot, plans compaction, and writes the report
to ``av_sensor_report.txt`` next to this script.
"""

from __future__ import annotations

from pathlib import Path

from lakehouse.av_sensor import (
    render_av_sensor_report,
    run_av_sensor_lakehouse,
)

ROOT = Path(__file__).resolve().parent


def main() -> None:
    lake_root = ROOT / "lakehouse_tables" / "av_sensor"
    report = run_av_sensor_lakehouse(lake_root, seed=7)
    text = render_av_sensor_report(report)
    (ROOT / "av_sensor_report.txt").write_text(text)
    print(text)


if __name__ == "__main__":
    main()
