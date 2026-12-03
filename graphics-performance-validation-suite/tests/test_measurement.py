import pytest

from graphics_perf_validation.content import make_workload
from graphics_perf_validation.measurement import (
    cost_breakdown_ms, model_frame_ms, measure, percentile, post_process, run_matrix)
from graphics_perf_validation.content import environment


def test_model_frame_ms_light_integrated():
    # vertex 12000/90e6*1000 = 0.1333 ms; fragment 7.2e6/1.2e9*1000 = 6.0 ms;
    # memory 4e6/34e9*1000 = 0.1176 ms; setup 0.35 ms; total 6.601 ms.
    w = make_workload("scene-light", "light")
    assert model_frame_ms(w, environment("integrated")) == pytest.approx(6.601, abs=0.001)


def test_breakdown_sums_to_model():
    w = make_workload("scene-heavy", "heavy")
    env = environment("discrete")
    assert sum(cost_breakdown_ms(w, env).values()) == pytest.approx(model_frame_ms(w, env))


def test_percentile_nearest_rank():
    values = list(range(1, 21))  # 1..20
    assert percentile(values, 50) == 10
    assert percentile(values, 95) == 19
    assert percentile(values, 99) == 20
    assert percentile(values, 100) == 20


def test_post_process_known_sample():
    stats = post_process([10.0, 20.0, 30.0])
    assert stats["count"] == 3
    assert stats["mean_ms"] == 20.0
    assert stats["median_ms"] == 20.0
    assert stats["p50_ms"] == 20.0
    assert stats["p95_ms"] == 30.0
    assert stats["min_ms"] == 10.0
    assert stats["max_ms"] == 30.0
    assert stats["fps"] == 50.0
    assert stats["stdev_ms"] == pytest.approx(8.1649658, abs=1e-5)


def test_post_process_empty_raises():
    with pytest.raises(ValueError):
        post_process([])


def test_measure_reps_and_jitter_bounds():
    w = make_workload("scene-medium", "medium")
    base = model_frame_ms(w, environment("discrete"))
    times = measure(w, "discrete", reps=25, seed=1)
    assert len(times) == 25
    assert all(base * 0.98 <= t <= base * 1.02 for t in times)


def test_measure_slowdown_scales_mean():
    w = make_workload("scene-medium", "medium")
    base = model_frame_ms(w, environment("discrete"))
    times = measure(w, "discrete", reps=25, seed=1, slowdown=1.15)
    assert sum(times) / len(times) == pytest.approx(base * 1.15, rel=0.02)


def test_run_matrix_keys_and_breakdown():
    w = make_workload("scene-light", "light")
    results = run_matrix([w], ["integrated", "discrete"], reps=5, seed=1)
    assert set(results) == {("scene-light", "integrated"), ("scene-light", "discrete")}
    assert results[("scene-light", "discrete")]["breakdown_ms"]["fragment_ms"] > 0
