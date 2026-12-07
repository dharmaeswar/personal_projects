import json
import os

import pandas as pd
import pytest

from mapdata.pipeline import run, to_frame


def test_pipeline_end_to_end(tmp_path):
    summary = run(str(tmp_path))
    assert summary["ingested_osm"] == 15
    assert summary["ingested_vendor"] == 12
    assert summary["normalized_rows"] == 27
    assert summary["conflated_pairs"] == 10
    assert summary["merged_rows"] == 17
    assert summary["passed_rows"] == 12
    assert summary["quarantined_rows"] == 5
    assert summary["check_counts"] == {
        "zero_length": 1,
        "invalid_coordinate": 1,
        "speed_out_of_range": 1,
        "duplicate_geometry": 1,
        "dangling_endpoint": 1,
    }
    assert summary["parquet_partitions"] == {"merged": 10, "osm": 1, "vendor": 1}
    assert summary["total_length_m"] > 20_000


def test_pipeline_outputs_are_readable_parquet(tmp_path):
    run(str(tmp_path))
    frames = []
    for root, _, files in os.walk(tmp_path):
        for f in files:
            if f.endswith(".parquet"):
                frames.append(pd.read_parquet(os.path.join(root, f)))
    assert len(frames) == 3
    df = pd.concat(frames, ignore_index=True)
    assert len(df) == 12
    assert set(df.columns) >= {"source", "name", "geometry", "geometry_wkt",
                               "length_m", "merged_from"}
    assert df["geometry"].apply(lambda b: isinstance(b, bytes)).all()


def test_quarantine_csv_lists_reasons(tmp_path):
    run(str(tmp_path))
    q = pd.read_csv(os.path.join(tmp_path, "quarantine.csv"))
    assert len(q) == 5
    assert set(q["reasons"]) == {"zero_length", "invalid_coordinate",
                                 "speed_out_of_range", "duplicate_geometry",
                                 "dangling_endpoint"}


def test_pipeline_is_deterministic(tmp_path):
    s1 = run(str(tmp_path / "a"))
    s2 = run(str(tmp_path / "b"))
    assert s1 == s2


def test_to_frame_wkb_round_trips():
    from mapdata.geometry import from_wkb_linestring
    rows = [{"source": "osm", "source_id": "1", "name": "Main St",
             "road_class": "primary", "speed_mph": 40, "oneway": False,
             "geometry": [(0.0, 0.0), (0.0, 0.01)], "merged_from": ["1"]}]
    df = to_frame(rows)
    assert from_wkb_linestring(df.iloc[0]["geometry"]) == [(0.0, 0.0), (0.0, 0.01)]
    assert df.iloc[0]["geometry_wkt"].startswith("LINESTRING")
