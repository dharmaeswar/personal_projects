"""End-to-end pipeline: generate -> normalise -> conflate -> validate -> write.

Output is partitioned Parquet (GeoParquet-style: a WKB `geometry` column
plus a WKT column, one file per source partition) and a QA summary JSON
with pass/fail counts and quarantine reasons — the HD/SD map-artifact
handoff shape, minus the live PostGIS/Databricks cluster (see README).
"""
import json
import os

import pandas as pd

from .conflate import conflate
from .generate import generate_osm_segments, generate_vendor_segments
from .geometry import bbox, line_length_m, to_wkb_linestring, to_wkt_linestring
from .ingest import normalize_all
from .validate import validate_rows


def to_frame(rows):
    recs = []
    for r in rows:
        lon0, lat0, lon1, lat1 = bbox(r["geometry"])
        recs.append({
            "source": r["source"],
            "source_id": r["source_id"],
            "name": r["name"],
            "road_class": r["road_class"],
            "speed_mph": r["speed_mph"],
            "oneway": r["oneway"],
            "length_m": round(line_length_m(r["geometry"]), 1),
            "min_lon": lon0, "min_lat": lat0, "max_lon": lon1, "max_lat": lat1,
            "geometry_wkt": to_wkt_linestring(r["geometry"]),
            "geometry": to_wkb_linestring(r["geometry"]),
            "merged_from": ",".join(r.get("merged_from", [r["source_id"]])),
        })
    return pd.DataFrame(recs)


def run(out_dir, seed=42):
    osm = generate_osm_segments(seed)
    vendor = generate_vendor_segments(seed)
    rows = normalize_all(osm, vendor)
    merged, n_pairs = conflate(rows)
    passed, quarantined, counts = validate_rows(merged)

    os.makedirs(out_dir, exist_ok=True)
    written = {}
    for source, part in to_frame(passed).groupby("source"):
        path = os.path.join(out_dir, f"source={source}", "part-00000.parquet")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        part.to_parquet(path, index=False)
        written[source] = len(part)

    qpath = os.path.join(out_dir, "quarantine.csv")
    if quarantined:
        pd.DataFrame([{
            "source": q["source"], "source_id": q["source_id"], "name": q["name"],
            "reasons": ";".join(q["quarantine_reasons"]),
        } for q in quarantined]).to_csv(qpath, index=False)

    summary = {
        "ingested_osm": len(osm),
        "ingested_vendor": len(vendor),
        "normalized_rows": len(rows),
        "conflated_pairs": n_pairs,
        "merged_rows": len(merged),
        "passed_rows": len(passed),
        "quarantined_rows": len(quarantined),
        "check_counts": counts,
        "parquet_partitions": written,
        "total_length_m": round(sum(line_length_m(r["geometry"]) for r in passed), 1),
    }
    with open(os.path.join(out_dir, "qa_summary.json"), "w") as f:
        json.dump(summary, f, indent=2)
    return summary
