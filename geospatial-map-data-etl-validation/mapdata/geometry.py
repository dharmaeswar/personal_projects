"""Pure-Python geometry helpers for the map-data pipeline.

No GeoPandas / Shapely / PostGIS here: the helpers are small, exact, and
fully tested, so the pipeline runs anywhere with the standard library.
They mirror the spatial operations the role does in PostGIS (ST_Length,
ST_DWithin, ST_AsBinary / ST_AsText) and in Spark SQL / GeoParquet.
"""
import math
import struct

EARTH_RADIUS_M = 6_371_008.8


def haversine_m(p1, p2):
    """Great-circle distance in metres between two (lon, lat) points."""
    lon1, lat1 = math.radians(p1[0]), math.radians(p1[1])
    lon2, lat2 = math.radians(p2[0]), math.radians(p2[1])
    dlon = lon2 - lon1
    dlat = lat2 - lat1
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def line_length_m(points):
    """Total length of a polyline (list of (lon, lat)) in metres."""
    return sum(haversine_m(points[i], points[i + 1]) for i in range(len(points) - 1))


def bbox(points):
    """(min_lon, min_lat, max_lon, max_lat) of a point list."""
    lons = [p[0] for p in points]
    lats = [p[1] for p in points]
    return min(lons), min(lats), max(lons), max(lats)


def valid_lon_lat(lon, lat):
    return -180.0 <= lon <= 180.0 and -90.0 <= lat <= 90.0


def to_wkt_linestring(points):
    coords = ", ".join(f"{lon:.6f} {lat:.6f}" for lon, lat in points)
    return f"LINESTRING ({coords})"


def to_wkb_linestring(points):
    """Encode a LineString as WKB (little-endian, SRID-less), like ST_AsBinary."""
    buf = bytearray()
    buf += struct.pack("<B", 1)          # little-endian
    buf += struct.pack("<I", 2)          # geometry type: LineString
    buf += struct.pack("<I", len(points))
    for lon, lat in points:
        buf += struct.pack("<dd", lon, lat)
    return bytes(buf)


def from_wkb_linestring(data):
    """Decode a WKB LineString produced by to_wkb_linestring (test helper)."""
    endian = "<" if data[0] == 1 else ">"
    (geom_type,) = struct.unpack_from(endian + "I", data, 1)
    if geom_type != 2:
        raise ValueError(f"expected LineString (2), got {geom_type}")
    (n,) = struct.unpack_from(endian + "I", data, 5)
    points = []
    off = 9
    for _ in range(n):
        lon, lat = struct.unpack_from(endian + "dd", data, off)
        points.append((lon, lat))
        off += 16
    return points


def endpoints_within_m(points_a, points_b, tol_m):
    """True if any endpoint of A is within tol_m of any endpoint of B."""
    ends_a = [points_a[0], points_a[-1]]
    ends_b = [points_b[0], points_b[-1]]
    return any(haversine_m(pa, pb) <= tol_m for pa in ends_a for pb in ends_b)


def _point_segment_distance_m(point, seg_a, seg_b):
    """Distance from a point to a segment, equirectangular projection (metres)."""
    lat0 = math.radians(point[1])
    kx = 111_320 * math.cos(lat0)  # metres per degree of longitude
    ky = 110_540                   # metres per degree of latitude

    def xy(p):
        return ((p[0] - point[0]) * kx, (p[1] - point[1]) * ky)

    ax, ay = xy(seg_a)
    bx, by = xy(seg_b)
    dx, dy = bx - ax, by - ay
    seg_len2 = dx * dx + dy * dy
    if seg_len2 == 0:
        return math.hypot(ax, ay)
    t = max(0.0, min(1.0, -(ax * dx + ay * dy) / seg_len2))
    return math.hypot(ax + t * dx, ay + t * dy)


def endpoint_connected(points, other_points, tol_m):
    """True if an endpoint of `points` touches `other_points` (topology check).

    A road connects to the network when one of its endpoints lies within
    tol_m of any vertex or segment of another road — crossings happen
    mid-segment in a real grid, so endpoint-to-endpoint alone is not
    enough (the PostGIS equivalent is ST_DWithin on the full geometry).
    """
    for end in (points[0], points[-1]):
        for i in range(len(other_points) - 1):
            if _point_segment_distance_m(end, other_points[i], other_points[i + 1]) <= tol_m:
                return True
    return False
