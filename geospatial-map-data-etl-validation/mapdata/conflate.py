"""Map conflation: merge the same road arriving from two sources.

Two records are the same road when their normalised names match AND an
endpoint of one lies within ENDPOINT_TOL_M of an endpoint of the other
(the spatial-join idea: ST_DWithin on endpoints, then a name check).
The merged record keeps the vendor geometry (the supplier feed is the
reference geometry here), records both source ids, and notes the
conflation so lineage survives to the output layer.
"""
from .geometry import endpoints_within_m
from .ingest import normalize_name

ENDPOINT_TOL_M = 30.0


def conflate(rows):
    """Return (merged_rows, n_conflated_pairs). Merged rows gain merged_from."""
    merged = []
    used = set()
    pairs = 0
    for i, row in enumerate(rows):
        if i in used:
            continue
        match = None
        for j in range(i + 1, len(rows)):
            if j in used:
                continue
            other = rows[j]
            if other["source"] == row["source"]:
                continue
            if normalize_name(other["name"]) != normalize_name(row["name"]):
                continue
            if endpoints_within_m(row["geometry"], other["geometry"], ENDPOINT_TOL_M):
                match = j
                break
        if match is None:
            merged.append(dict(row, merged_from=[row["source_id"]]))
            continue
        other = rows[match]
        used.add(match)
        pairs += 1
        vendor = other if other["source"] == "vendor" else row
        osm = row if other["source"] == "vendor" else other
        merged.append({
            "source": "merged",
            "source_id": vendor["source_id"],
            "name": vendor["name"],
            "road_class": vendor["road_class"],
            "speed_mph": vendor["speed_mph"],
            "oneway": vendor["oneway"],
            "geometry": vendor["geometry"],
            "merged_from": [osm["source_id"], vendor["source_id"]],
        })
    return merged, pairs
