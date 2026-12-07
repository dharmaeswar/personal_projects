import math

import pytest

from mapdata.geometry import (bbox, from_wkb_linestring, haversine_m,
                              line_length_m, to_wkb_linestring,
                              to_wkt_linestring, valid_lon_lat)


def test_haversine_known_distance():
    # 0.01 degrees of latitude ~ 1,111.9 m at this latitude.
    d = haversine_m((0.0, 0.0), (0.0, 0.01))
    assert 1110 < d < 1113


def test_haversine_zero_for_same_point():
    assert haversine_m((-117.83, 33.67), (-117.83, 33.67)) == 0.0


def test_line_length_sums_segments():
    pts = [(0.0, 0.0), (0.0, 0.01), (0.01, 0.01)]
    assert line_length_m(pts) == pytest.approx(
        haversine_m(pts[0], pts[1]) + haversine_m(pts[1], pts[2]))


def test_bbox():
    assert bbox([(1.0, 2.0), (3.0, 4.0)]) == (1.0, 2.0, 3.0, 4.0)


def test_valid_lon_lat():
    assert valid_lon_lat(-117.83, 33.67)
    assert not valid_lon_lat(-117.83, 95.0)
    assert not valid_lon_lat(200.0, 33.67)


def test_wkt_format():
    assert to_wkt_linestring([(1.0, 2.0), (3.0, 4.0)]) == (
        "LINESTRING (1.000000 2.000000, 3.000000 4.000000)")


def test_wkb_round_trip():
    import math
    pts = [(-117.8312, 33.6703), (-117.8312, 33.6903)]
    decoded = from_wkb_linestring(to_wkb_linestring(pts))
    assert len(decoded) == len(pts)
    for (a_lon, a_lat), (b_lon, b_lat) in zip(decoded, pts):
        assert math.isclose(a_lon, b_lon) and math.isclose(a_lat, b_lat)


def test_wkb_is_bytes_and_typed_linestring():
    data = to_wkb_linestring([(0.0, 0.0), (1.0, 1.0)])
    assert isinstance(data, bytes)
    assert data[0] == 1  # little-endian marker
    assert int.from_bytes(data[1:5], "little") == 2  # LineString
