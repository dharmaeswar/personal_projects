import json
import os

from graphics_perf_validation.indicators import (
    health_table, trend_slope, trend_direction, write_report, write_svg)


def _stats(mean, p95, fps=100.0, workload="scene-light"):
    return {"workload": workload, "environment": "discrete",
            "mean_ms": mean, "p95_ms": p95, "fps": fps}


def test_health_pass_and_fail():
    rows = health_table({("scene-light", "discrete"): _stats(10.0, 11.0),
                         ("scene-heavy", "discrete"): _stats(20.0, 22.0, workload="scene-heavy")})
    by_key = {(r["workload"], r["environment"]): r for r in rows}
    assert by_key[("scene-light", "discrete")]["status"] == "PASS"
    assert by_key[("scene-heavy", "discrete")]["status"] == "FAIL"


def test_trend_slope_rising_series():
    points = [{"p95_ms": 10.0}, {"p95_ms": 11.0}, {"p95_ms": 12.0}]
    assert trend_slope(points) == 1.0


def test_trend_slope_flat_series():
    assert trend_slope([{"p95_ms": 10.0}, {"p95_ms": 10.0}]) == 0.0


def test_trend_direction_words():
    assert trend_direction([{"p95_ms": 10.0}, {"p95_ms": 11.0}, {"p95_ms": 12.0}]).startswith("worsening")
    assert trend_direction([{"p95_ms": 12.0}, {"p95_ms": 11.0}, {"p95_ms": 10.0}]).startswith("improving")
    assert trend_direction([{"p95_ms": 10.0}, {"p95_ms": 10.0}]).startswith("flat")


def test_write_svg_creates_chart():
    path = write_svg([{"p95_ms": 10.0}, {"p95_ms": 12.0}], "/tmp/test-trend.svg")
    text = open(path).read()
    assert text.startswith("<svg")
    assert "polyline" in text
    os.remove(path)


def test_write_report_writes_all_artifacts(tmp_path):
    results = {("scene-light", "discrete"): _stats(10.0, 11.0)}
    health, trends = write_report(results, {}, str(tmp_path))
    assert len(health) == 1 and health[0]["status"] == "PASS"
    assert json.loads((tmp_path / "health.json").read_text())[0]["p95_ms"] == 11.0
    assert (tmp_path / "health.csv").exists()
    assert json.loads((tmp_path / "trends.json").read_text())["scene-light|discrete"]["direction"].startswith("flat")
    assert (tmp_path / "trend-scene-light-discrete.svg").exists()
