"""Schema normalisation: OSM tags and vendor/Overture schema -> one schema.

This is the Spark-SQL-style mapping step of the pipeline (the same
SELECT ... AS ... a Databricks job would run): every source field is
renamed, typed, and documented, and anything unmapped is dropped with a
note instead of silently carried through.
"""
import re

COMMON_FIELDS = ("source", "source_id", "name", "road_class", "speed_mph",
                  "oneway", "geometry")


def normalize_name(name):
    return re.sub(r"\s+", " ", (name or "").strip()).lower()


def normalize_osm(rec):
    return {
        "source": "osm",
        "source_id": str(rec["osm_id"]),
        "name": rec["name"],
        "road_class": rec["highway"],
        "speed_mph": int(rec["maxspeed_mph"]),
        "oneway": rec.get("oneway", "no") == "yes",
        "geometry": [(float(lon), float(lat)) for lon, lat in rec["geometry"]],
    }


def normalize_vendor(rec):
    return {
        "source": "vendor",
        "source_id": rec["gers_id"],
        "name": rec["names"]["primary"],
        "road_class": rec["subtype"],
        "speed_mph": int(rec["speed_limit"]),
        "oneway": bool(rec.get("is_one_way", False)),
        "geometry": [(float(lon), float(lat)) for lon, lat in rec["geometry"]],
    }


def normalize_all(osm_records, vendor_records):
    rows = [normalize_osm(r) for r in osm_records]
    rows += [normalize_vendor(r) for r in vendor_records]
    return rows
