from sensor_sim import Scene, Lidar, Weather
from sensor_sim.evaluation import (histogram_gap, detect_and_score,
                                   range_histogram, reference_histogram)
from sensor_sim.weather import make_rng


def _points():
    # Dense scan: the default 72 x 3 grid puts ~1 ray on each box
    # face, so the downstream detector finds 0 clusters and the
    # detector test fails. Same config as run_demo.py.
    lidar = Lidar(azimuth_steps=720,
                  elevation_deg=(-12.0, -10.0, -8.0, -6.0, -4.0,
                                 -2.0, 0.0, 2.0, 4.0, 6.0))
    return lidar.scan(Scene.demo_scene(seed=7), Weather.clear(),
                      make_rng(7))


def test_range_histogram_is_normalised():
    hist = range_histogram(_points())
    assert len(hist) == 8
    assert abs(sum(hist) - 1.0) < 1e-9
    assert all(0.0 <= v <= 1.0 for v in hist)


def test_reference_histogram_is_normalised_and_falling():
    ref = reference_histogram(8)
    assert abs(sum(ref) - 1.0) < 1e-9
    assert all(ref[i] >= ref[i + 1] for i in range(7))


def test_histogram_gap_is_small_for_clear_scan():
    # A clear-weather synthetic scan should sit close to the
    # reference range distribution; a large gap means the scan grid
    # or the geometry is wrong, not that the scene is realistic.
    assert histogram_gap(_points()) < 0.15


def test_downstream_detector_finds_most_boxes():
    score = detect_and_score(_points(), Scene.demo_scene(seed=7))
    assert score["boxes_total"] == 5
    assert score["boxes_detected"] >= 3
    assert score["recall"] >= 0.6
    assert score["precision"] >= 0.5


def test_detector_scores_zero_on_empty_cloud():
    score = detect_and_score([], Scene.demo_scene(seed=7))
    assert score["precision"] == 0.0
    assert score["recall"] == 0.0
    assert score["boxes_detected"] == 0
