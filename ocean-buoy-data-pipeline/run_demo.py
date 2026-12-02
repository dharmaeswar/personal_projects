"""Seeded synthetic buoy data + end-to-end demo run.

Generates two days of 10-minute observations for two Pacific buoys
(46029 Columbia River Bar, 46050 Stonewall Bank), injects a few known
defects (a spike, a stuck sensor, an out-of-range value, a missing
field), runs the pipeline, and prints the report.
"""

from __future__ import annotations

import random
import sys
from datetime import datetime, timedelta

from buoy_pipeline.service import process_batch

STATIONS = {
    "46029": {"lat": 46.14, "lon": -124.51, "name": "Columbia River Bar"},
    "46050": {"lat": 44.64, "lon": -124.50, "name": "Stonewall Bank"},
}


def seed_records(seed: int = 7) -> list[dict]:
    rng = random.Random(seed)
    records = []
    start = datetime(2026, 12, 1, 0, 0, 0)
    for station in STATIONS:
        for step in range(288):  # 2 days x 144 samples
            ts = start + timedelta(minutes=10 * step)
            wave = round(1.5 + 0.8 * rng.random(), 2)
            record = {
                "station_id": station,
                "timestamp": ts.strftime("%Y-%m-%dT%H:%M:%S"),
                "wave_height_m": wave,
                "wave_period_s": round(7 + 3 * rng.random(), 1),
                "wind_speed_ms": round(4 + 6 * rng.random(), 1),
                "wind_dir_deg": round(rng.random() * 360, 0),
                "air_temp_c": round(8 + 4 * rng.random(), 1),
                "sea_temp_c": round(10 + 2 * rng.random(), 1),
                "salinity_psu": round(32 + 1.5 * rng.random(), 2),
            }
            records.append(record)
    # Injected defects, each with a known expected flag:
    records[10]["wave_height_m"] = 45.0          # range:wave_height_m
    records[50]["sea_temp_c"] = 28.0             # spike:sea_temp_c
    for i in range(100, 106):                    # stuck:sea_temp_c
        records[i]["sea_temp_c"] = 11.5
    records[200]["salinity_psu"] = "MM"          # missing:salinity_psu
    records.append({"station_id": "46029"})      # parse error: no timestamp
    return records


def main(store_root: str = "data"):
    report = process_batch(seed_records(), store_root)
    print(f"received={report['received']} parsed={report['parsed']} "
          f"chunks={report['chunks_written']}")
    print(f"QC: {report['qc']}")
    for error in report["parse_errors"]:
        print("parse error:", error["error"])
    for summary in report["daily_summaries"]:
        print(f"{summary['station_id']} {summary['date']}: "
              f"{summary['samples']} samples, "
              f"{summary['qc_pass_pct']}% QC pass, "
              f"mean wave {summary['mean_wave_height_m']} m, "
              f"max wave {summary['max_wave_height_m']} m, "
              f"completeness {summary['completeness_pct']}%")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data")
