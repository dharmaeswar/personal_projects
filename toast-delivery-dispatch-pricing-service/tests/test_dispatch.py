import pytest

from delivery.dispatch import Driver, estimate_eta_minutes, match_driver


def test_closest_best_rated_wins():
    drivers = [
        Driver("D1", rating=4.9, distance_km=1.2),
        Driver("D2", rating=4.7, distance_km=3.5, active_deliveries=1),
        Driver("D3", rating=4.5, distance_km=8.0),
    ]
    assert match_driver(drivers, "ORD-1").driver_id == "D1"


def test_loaded_driver_loses_to_farther_free_driver():
    drivers = [
        Driver("D1", rating=4.9, distance_km=1.0, active_deliveries=2),
        Driver("D2", rating=4.8, distance_km=2.0, active_deliveries=0),
    ]
    # D1 score 2 - 24.5 + 20 = -2.5; D2 score 4 - 24 + 0 = -20 -> D2 wins
    assert match_driver(drivers, "ORD-1").driver_id == "D2"


def test_offline_and_full_drivers_excluded():
    drivers = [
        Driver("D1", rating=5.0, distance_km=0.5, online=False),
        Driver("D2", rating=5.0, distance_km=0.5, active_deliveries=3),
        Driver("D3", rating=4.0, distance_km=20.0),
    ]
    assert match_driver(drivers, "ORD-1") is None


def test_no_drivers_returns_none():
    assert match_driver([], "ORD-1") is None


def test_tie_breaks_by_driver_id():
    drivers = [
        Driver("D2", rating=4.5, distance_km=2.0),
        Driver("D1", rating=4.5, distance_km=2.0),
    ]
    assert match_driver(drivers, "ORD-1").driver_id == "D1"


def test_eta_grows_with_distance_and_load():
    assert estimate_eta_minutes(0.0, 0) == 8
    assert estimate_eta_minutes(10.0, 2) == 48  # 30 + 10 + 8
    with pytest.raises(ValueError):
        estimate_eta_minutes(-1.0, 0)
