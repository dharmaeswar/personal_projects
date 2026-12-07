from mapdata.conflate import conflate
from mapdata.generate import generate_osm_segments, generate_vendor_segments
from mapdata.ingest import normalize_all, normalize_name, normalize_osm, normalize_vendor


def test_normalize_name_trims_and_lowers():
    assert normalize_name("  Jamboree   Road ") == "jamboree road"


def test_normalize_osm_maps_fields():
    rec = normalize_osm({"osm_id": 1, "name": "Main St", "highway": "primary",
                         "maxspeed_mph": 45, "oneway": "yes",
                         "geometry": [(0.0, 0.0), (0.0, 0.01)]})
    assert rec == {"source": "osm", "source_id": "1", "name": "Main St",
                   "road_class": "primary", "speed_mph": 45, "oneway": True,
                   "geometry": [(0.0, 0.0), (0.0, 0.01)]}


def test_normalize_vendor_maps_fields():
    rec = normalize_vendor({"gers_id": "G-1", "names": {"primary": "Main St"},
                            "theme": "transportation", "class": "road",
                            "subtype": "primary", "speed_limit": 45,
                            "is_one_way": False,
                            "geometry": [(0.0, 0.0), (0.0, 0.01)]})
    assert rec["source"] == "vendor" and rec["source_id"] == "G-1"
    assert rec["road_class"] == "primary" and rec["speed_mph"] == 45
    assert rec["oneway"] is False


def test_generate_counts():
    assert len(generate_osm_segments()) == 15   # 10 roads + 4 defects + 1 duplicate
    assert len(generate_vendor_segments()) == 12  # 10 roads + 1 vendor-only + 1 duplicate


def test_conflate_merges_same_road_from_both_sources():
    rows = normalize_all(generate_osm_segments(), generate_vendor_segments())
    merged, pairs = conflate(rows)
    assert pairs == 10  # one per shared road
    merged_names = [r["name"] for r in merged if r["source"] == "merged"]
    assert "Jamboree Road" in merged_names
    assert len(merged) == len(rows) - pairs


def test_conflate_keeps_vendor_geometry_and_lineage():
    rows = normalize_all(generate_osm_segments(), generate_vendor_segments())
    merged, _ = conflate(rows)
    jamb = next(r for r in merged if r["name"] == "Jamboree Road")
    assert jamb["source"] == "merged"
    assert len(jamb["merged_from"]) == 2
    assert "1000" in jamb["merged_from"] and "GERS-5000" in jamb["merged_from"]


def test_conflate_does_not_merge_different_roads():
    rows = [{"source": "osm", "source_id": "1", "name": "Alpha Road",
             "road_class": "primary", "speed_mph": 40, "oneway": False,
             "geometry": [(0.0, 0.0), (0.0, 0.01)]},
            {"source": "vendor", "source_id": "G-1", "name": "Beta Road",
             "road_class": "primary", "speed_mph": 40, "oneway": False,
             "geometry": [(0.0, 0.0), (0.0, 0.01)]}]
    merged, pairs = conflate(rows)
    assert pairs == 0 and len(merged) == 2
