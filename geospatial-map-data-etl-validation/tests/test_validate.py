from mapdata.geometry import endpoint_connected
from mapdata.validate import validate_rows


def _row(name="Test Road", geometry=None, speed_mph=40):
    return {"source": "osm", "source_id": "1", "name": name,
            "road_class": "primary", "speed_mph": speed_mph,
            "oneway": False,
            "geometry": geometry or [(0.0, 0.0), (0.0, 0.01)]}


def test_valid_row_passes():
    passed, quarantined, _ = validate_rows(
        [_row(), _row(name="Other Road", geometry=[(0.0, 0.0), (0.01, 0.0)])])
    assert len(passed) == 2 and quarantined == []


def test_invalid_coordinate_quarantined():
    _, quarantined, counts = validate_rows(
        [_row(geometry=[(0.0, 0.0), (0.0, 95.0)])])
    assert quarantined[0]["quarantine_reasons"] == ["invalid_coordinate"]
    assert counts["invalid_coordinate"] == 1


def test_zero_length_quarantined():
    _, quarantined, _ = validate_rows(
        [_row(geometry=[(0.0, 0.0), (0.0, 0.0)])])
    assert "zero_length" in quarantined[0]["quarantine_reasons"]


def test_speed_out_of_range_quarantined():
    _, quarantined, _ = validate_rows([_row(speed_mph=250)])
    assert "speed_out_of_range" in quarantined[0]["quarantine_reasons"]


def test_duplicate_geometry_quarantined():
    # A third road shares an endpoint with the first, so the first survives
    # the dangling check and only the exact duplicate is quarantined.
    near = _row(name="Near Road", geometry=[(0.0, 0.0), (0.01, 0.0)])
    _, quarantined, counts = validate_rows([_row(), _row(), near])
    assert len(quarantined) == 1
    assert "duplicate_geometry" in quarantined[0]["quarantine_reasons"]


def test_dangling_endpoint_quarantined():
    # Two connected roads plus one far away: only the far road is dangling.
    near = _row(name="Near Road", geometry=[(0.0, 0.0), (0.01, 0.0)])
    far = _row(name="Far Road", geometry=[(1.0, 1.0), (1.0, 1.01)])
    _, quarantined, counts = validate_rows([_row(), near, far])
    assert len(quarantined) == 1
    assert quarantined[0]["name"] == "Far Road"
    assert counts["dangling_endpoint"] == 1


def test_endpoint_connected_crossing_mid_segment():
    # Vertical road's lower endpoint sits on the horizontal road mid-segment.
    vertical = [(0.0, 0.005), (0.0, 0.01)]
    horizontal = [(-0.01, 0.005), (0.01, 0.005)]
    assert endpoint_connected(vertical, horizontal, 100.0)
    assert not endpoint_connected([(1.0, 1.0), (1.0, 1.01)], horizontal, 100.0)


def test_missing_name_quarantined():
    _, quarantined, _ = validate_rows([_row(name="   ")])
    assert "missing_name" in quarantined[0]["quarantine_reasons"]
