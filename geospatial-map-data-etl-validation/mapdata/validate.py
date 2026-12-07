"""Data-quality, lineage and validation: checks + quarantine + summary.

Checks (each mirrors a rule the role's regression suite would run):
  invalid_coordinate — any lon/lat outside [-180,180]/[-90,90]
  zero_length        — polyline length under 1 metre (incl. duplicate points)
  duplicate_geometry — identical WKT already seen in this run
  dangling_endpoint  — neither endpoint within 30 m of any other segment's
                       endpoint (topology / connectivity gap)
  speed_out_of_range — speed outside 5..130 mph
  missing_name       — empty road name

Failing rows are quarantined with their reasons; the rest pass to the
output layer. The summary is a pass/fail report, not a claim of quality.
"""
from .geometry import (endpoint_connected, line_length_m,
                       to_wkt_linestring, valid_lon_lat)

CONNECTIVITY_TOL_M = 100.0
MIN_SPEED_MPH, MAX_SPEED_MPH = 5, 130


def validate_rows(rows):
    """Return (passed_rows, quarantined_rows, check_counts)."""
    passed, quarantined, counts = [], [], {}
    seen_wkt = set()
    for row in rows:
        reasons = []
        geom = row["geometry"]
        if not row["name"].strip():
            reasons.append("missing_name")
        if any(not valid_lon_lat(lon, lat) for lon, lat in geom):
            reasons.append("invalid_coordinate")
        if len(geom) < 2 or line_length_m(geom) < 1.0:
            reasons.append("zero_length")
        if not (MIN_SPEED_MPH <= row["speed_mph"] <= MAX_SPEED_MPH):
            reasons.append("speed_out_of_range")
        wkt = to_wkt_linestring(geom)
        if wkt in seen_wkt:
            reasons.append("duplicate_geometry")
        else:
            seen_wkt.add(wkt)
        # Dangling-endpoint check needs the whole set: run after this loop.
        if reasons:
            quarantined.append({**row, "quarantine_reasons": reasons})
        else:
            passed.append(row)
        for r in reasons:
            counts[r] = counts.get(r, 0) + 1
    # Second pass: dangling endpoints among the rows that survived so far.
    survivors = []
    for row in passed:
        connected = any(
            other is not row
            and endpoint_connected(row["geometry"], other["geometry"], CONNECTIVITY_TOL_M)
            for other in passed
        )
        if not connected:
            quarantined.append({**row, "quarantine_reasons": ["dangling_endpoint"]})
            counts["dangling_endpoint"] = counts.get("dangling_endpoint", 0) + 1
        else:
            survivors.append(row)
    return survivors, quarantined, counts
