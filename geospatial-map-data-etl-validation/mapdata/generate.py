"""Seeded synthetic map data: two sources for the same road network.

Source 1 ("osm") mimics OpenStreetMap-style records: highway tags and
free-text names. Source 2 ("vendor") mimics a commercial / Overture-style
feed: theme + class schema and GERS-like stable ids. Both describe the
same fictional Irvine-area street grid, so conflation has real overlaps
to resolve — and planted defects for the validation stage to catch.

All data is synthetic and seeded (seed 42). No real map data, no real
roads beyond public street names used as labels, nothing from a real
supplier feed.
"""
import random

BASE_LON, BASE_LAT = -117.8312, 33.6703  # fictional grid near Irvine, CA

# (name, start_lon, start_lat, end_lon, end_lat, highway, speed_mph)
ROADS = [
    ("Jamboree Road", -117.8312, 33.6703, -117.8312, 33.6903, "primary", 45),
    ("Irvine Boulevard", -117.8412, 33.6803, -117.8112, 33.6803, "primary", 45),
    ("Culver Drive", -117.8212, 33.6703, -117.8212, 33.6903, "secondary", 40),
    ("Harvard Avenue", -117.8262, 33.6703, -117.8262, 33.6903, "secondary", 35),
    ("Barranca Parkway", -117.8412, 33.6753, -117.8112, 33.6753, "secondary", 40),
    ("Alton Parkway", -117.8412, 33.6853, -117.8112, 33.6853, "primary", 50),
    ("Walnut Avenue", -117.8412, 33.6703, -117.8112, 33.6703, "tertiary", 25),
    ("Michelson Drive", -117.8362, 33.6703, -117.8362, 33.6903, "tertiary", 35),
    ("Edge West Road", -117.8412, 33.6703, -117.8412, 33.6903, "tertiary", 25),
    ("Edge East Road", -117.8112, 33.6703, -117.8112, 33.6903, "tertiary", 25),
]

VENDOR_THEME = {
    "primary": ("transportation", "road"),
    "secondary": ("transportation", "road"),
    "tertiary": ("transportation", "road"),
}


def _midpoint_jitter(rng, a, b):
    mid_lon = (a[0] + b[0]) / 2 + rng.uniform(-0.0004, 0.0004)
    mid_lat = (a[1] + b[1]) / 2 + rng.uniform(-0.0004, 0.0004)
    return (round(mid_lon, 6), round(mid_lat, 6))


def generate_osm_segments(seed=42):
    """OSM-style records: one segment per road, 3-point polylines."""
    rng = random.Random(seed)
    out = []
    for i, (name, lon1, lat1, lon2, lat2, highway, speed) in enumerate(ROADS):
        start, end = (lon1, lat1), (lon2, lat2)
        geom = [start, _midpoint_jitter(rng, start, end), end]
        out.append({
            "osm_id": 1000 + i,
            "name": name,
            "highway": highway,
            "maxspeed_mph": speed,
            "oneway": "no",
            "geometry": geom,
        })
    # Planted defects the validator must catch:
    out.append({"osm_id": 2001, "name": "Zero Length Court", "highway": "residential",
                "maxspeed_mph": 25, "oneway": "no",
                "geometry": [(-117.8300, 33.6800), (-117.8300, 33.6800)]})
    out.append({"osm_id": 2002, "name": "Bad Coordinate Way", "highway": "residential",
                "maxspeed_mph": 25, "oneway": "no",
                "geometry": [(-117.8300, 33.6800), (-117.8300, 95.0000)]})
    out.append({"osm_id": 2003, "name": "Dangling Spur", "highway": "residential",
                "maxspeed_mph": 25, "oneway": "no",
                "geometry": [(-117.8000, 33.6600), (-117.8000, 33.6650)]})
    out.append({"osm_id": 2004, "name": "Speedy Alley", "highway": "residential",
                "maxspeed_mph": 250, "oneway": "no",
                "geometry": [(-117.8350, 33.6720), (-117.8350, 33.6740)]})
    # Exact duplicate of the first road (different osm_id) — dedup target.
    out.append(dict(out[0], osm_id=2005))
    return out


def generate_vendor_segments(seed=42):
    """Vendor / Overture-style records for the same roads (different schema)."""
    rng = random.Random(seed + 7)
    out = []
    for i, (name, lon1, lat1, lon2, lat2, highway, speed) in enumerate(ROADS):
        theme, cls = VENDOR_THEME[highway]
        start, end = (lon1, lat1), (lon2, lat2)
        # Vendor geometry is the same road with a slightly shifted midpoint,
        # the way two suppliers disagree by a few metres on the same road.
        geom = [start, _midpoint_jitter(rng, start, end), end]
        out.append({
            "gers_id": f"GERS-{5000 + i}",
            "names": {"primary": name},
            "theme": theme,
            "class": cls,
            "subtype": highway,
            "speed_limit": speed,
            "is_one_way": False,
            "geometry": geom,
        })
    # Vendor-only road (no OSM counterpart) and a vendor duplicate of road 2.
    out.append({
        "gers_id": "GERS-5999", "names": {"primary": "Vendor Only Lane"},
        "theme": "transportation", "class": "road", "subtype": "residential",
        "speed_limit": 25, "is_one_way": False,
        "geometry": [(-117.8390, 33.6710), (-117.8390, 33.6730)],
    })
    out.append(dict(out[1], gers_id="GERS-5998"))
    return out
