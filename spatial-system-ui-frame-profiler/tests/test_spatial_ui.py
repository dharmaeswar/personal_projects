"""Tests for the spatial system UI frame profiler."""

import json
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest

from spatial_ui.geometry import Panel, Vec3
from spatial_ui.hit_test import dwell_hits, gaze_hit, gaze_toward
from spatial_ui.layout import Scene
from spatial_ui.pipeline import load_scene, run
from spatial_ui.profiler import FRAME_BUDGET_MS, profile

ORIGIN = Vec3(0.0, 0.0, 0.0)
SCENES = os.path.join(os.path.dirname(__file__), "..", "scenes")


def _panel(pid="main", centre=(0.0, 0.0, -1.5), w=1.0, h=0.6, yaw=0.0):
    return Panel(pid, Vec3(*centre), w, h, yaw)


# --- geometry ---

def test_panel_normal_faces_viewer_at_zero_yaw():
    p = _panel()
    assert p.normal() == Vec3(0.0, 0.0, 1.0)


def test_panel_corners_are_symmetric():
    p = _panel(w=1.0, h=0.6)
    corners = p.corners()
    assert len(corners) == 4
    assert corners[0].x == pytest.approx(-0.5)
    assert corners[1].x == pytest.approx(0.5)
    assert corners[0].y == pytest.approx(0.3)
    assert corners[2].y == pytest.approx(-0.3)


def test_angular_size_shrinks_with_distance():
    near = _panel(centre=(0.0, 0.0, -1.0))
    far = _panel(centre=(0.0, 0.0, -2.0))
    assert near.angular_size_deg(ORIGIN) > far.angular_size_deg(ORIGIN)


def test_viewing_angle_zero_when_square_on():
    assert _panel().viewing_angle_deg(ORIGIN) == pytest.approx(0.0)


def test_viewing_angle_grows_when_turned():
    assert _panel(yaw=30.0).viewing_angle_deg(ORIGIN) == pytest.approx(30.0)


def test_invalid_panel_dimensions_rejected():
    with pytest.raises(ValueError):
        _panel(w=0.0)
    with pytest.raises(ValueError):
        _panel(h=-1.0)


def test_zero_vector_cannot_be_normalized():
    with pytest.raises(ValueError):
        Vec3(0.0, 0.0, 0.0).normalized()


# --- layout validation ---

def test_clean_scene_is_shippable():
    scene = Scene("clean").add(_panel())
    assert scene.is_shippable()
    assert scene.validate() == []


def test_panel_too_close_is_an_error():
    scene = Scene("close").add(_panel(centre=(0.0, 0.0, -0.3)))
    issues = scene.validate()
    assert any(i.rule == "min-distance" and i.severity == "error"
               for i in issues)


def test_panel_too_far_is_an_error():
    scene = Scene("far").add(_panel(centre=(0.0, 0.0, -4.0)))
    assert any(i.rule == "max-distance" for i in scene.validate())


def test_tiny_panel_warns_on_angular_size():
    scene = Scene("tiny").add(_panel(w=0.1, h=0.05))
    issues = scene.validate()
    assert any(i.rule == "angular-size" and i.severity == "warning"
               for i in issues)


def test_turned_panel_is_an_error():
    scene = Scene("turned").add(_panel(yaw=60.0))
    assert any(i.rule == "viewing-angle" for i in scene.validate())


def test_overlapping_panels_are_flagged():
    scene = (Scene("overlap")
             .add(_panel("a", centre=(0.0, 0.0, -1.5)))
             .add(_panel("b", centre=(0.4, 0.0, -1.5))))
    assert any(i.rule == "overlap" for i in scene.validate())


def test_separated_panels_pass():
    scene = (Scene("apart")
             .add(_panel("a", centre=(-0.8, 0.0, -1.5)))
             .add(_panel("b", centre=(0.8, 0.0, -1.5))))
    assert scene.is_shippable()


def test_duplicate_panel_id_rejected():
    scene = Scene("dup").add(_panel("a"))
    with pytest.raises(ValueError):
        scene.add(_panel("a"))


def test_high_panel_warns_on_elevation():
    scene = Scene("high").add(_panel(centre=(0.0, 1.2, -1.5)))
    assert any(i.rule == "elevation" for i in scene.validate())


# --- hit-testing ---

def test_gaze_hits_centred_panel():
    hit = gaze_hit(ORIGIN, gaze_toward(Vec3(0.0, 0.0, -1.5)), [_panel()])
    assert hit is not None
    assert hit.panel_id == "main"
    assert hit.distance_m == pytest.approx(1.5)
    assert hit.is_centre()


def test_gaze_misses_when_aimed_away():
    hit = gaze_hit(ORIGIN, gaze_toward(Vec3(3.0, 0.0, -1.5)), [_panel()])
    assert hit is None


def test_nearest_panel_wins_when_overlapping():
    near = _panel("near", centre=(0.0, 0.0, -1.0))
    far = _panel("far", centre=(0.0, 0.0, -2.0))
    hit = gaze_hit(ORIGIN, gaze_toward(Vec3(0.0, 0.0, -1.5)), [far, near])
    assert hit.panel_id == "near"


def test_hit_local_coordinates_at_edge():
    hit = gaze_hit(ORIGIN, gaze_toward(Vec3(0.49, 0.0, -1.5)), [_panel()])
    assert hit is not None
    assert hit.local_x == pytest.approx(0.98, abs=0.02)
    assert not hit.is_centre()


def test_dwell_requires_consecutive_samples():
    panels = [_panel()]
    on = [gaze_toward(Vec3(0.0, 0.0, -1.5))] * 3
    assert dwell_hits(ORIGIN, on, panels, dwell_frames=3) == "main"
    mixed = [gaze_toward(Vec3(0.0, 0.0, -1.5)),
             gaze_toward(Vec3(3.0, 0.0, -1.5)),
             gaze_toward(Vec3(0.0, 0.0, -1.5))]
    assert dwell_hits(ORIGIN, mixed, panels, dwell_frames=3) is None


def test_parallel_ray_never_hits():
    hit = gaze_hit(ORIGIN, Vec3(1.0, 0.0, 0.0), [_panel()])
    assert hit is None


# --- profiler ---

def test_frame_budget_is_90hz():
    assert FRAME_BUDGET_MS == pytest.approx(11.111, abs=0.001)


def test_empty_scene_stays_in_budget():
    stats = profile(Scene("empty"), frames=90)
    assert stats.over_budget_frames == 0
    assert stats.mean_frame_ms < FRAME_BUDGET_MS


def test_more_panels_cost_more_frame_time():
    small = profile(Scene("s").add(_panel("a")), frames=30)
    big = (Scene("b").add(_panel("a")).add(_panel("b", centre=(0.8, 0.0, -1.5)))
           .add(_panel("c", centre=(-0.8, 0.0, -1.5))))
    big_stats = profile(big, frames=30)
    assert big_stats.mean_frame_ms > small.mean_frame_ms


def test_profile_is_deterministic():
    scene = Scene("d").add(_panel())
    first = profile(scene, frames=60).summary()
    second = profile(scene, frames=60).summary()
    assert first == second


def test_p95_is_at_least_the_mean():
    stats = profile(Scene("p").add(_panel()), frames=90)
    assert stats.p95_frame_ms >= stats.mean_frame_ms


def test_zero_frames_rejected():
    with pytest.raises(ValueError):
        profile(Scene("z"), frames=0)


# --- end-to-end pipeline ---

def test_demo_scene_loads_and_is_shippable():
    scene, _ = load_scene(os.path.join(SCENES, "home-view.json"))
    assert len(scene.panels) == 3
    assert scene.is_shippable()


def test_demo_scene_report_has_all_sections():
    report = run(os.path.join(SCENES, "home-view.json"),
                 gaze_target=(0.0, 0.0, -1.5), frames=90)
    assert report["shippable"] is True
    assert report["gaze_hit"]["panel"] == "home"
    assert report["frame_profile"]["frames"] == 90
    assert report["frame_profile"]["over_budget_frames"] == 0
    assert report["layout_issues"] == []


def test_bad_scene_report_is_not_shippable():
    scene_path = os.path.join(SCENES, "bad-layout.json")
    report = run(scene_path, frames=30)
    assert report["shippable"] is False
    rules = {i["rule"] for i in report["layout_issues"]}
    assert "min-distance" in rules
    assert "overlap" in rules


def test_report_is_json_serializable():
    report = run(os.path.join(SCENES, "home-view.json"), frames=10)
    assert json.loads(json.dumps(report)) == report


# --- animation: spring physics ---

from spatial_ui.animation import (
    GestureStateMachine,
    SpringConfig,
    ease_in_out_cubic,
    max_overshoot,
    sample_transition,
    settle_time,
    spring_progress,
)


def test_spring_starts_at_zero_and_settles_at_one():
    cfg = SpringConfig(stiffness=180.0, damping_ratio=0.7)
    assert spring_progress(0.0, cfg) == 0.0
    assert spring_progress(5.0, cfg) == pytest.approx(1.0, abs=1e-3)


def test_underdamped_spring_overshoots_and_rings():
    cfg = SpringConfig(stiffness=180.0, damping_ratio=0.3)
    assert max_overshoot(cfg) > 0.05
    samples = sample_transition(cfg, duration_s=1.0)
    assert len(samples) == 91  # 90 Hz + the t=0 sample
    assert samples[0][1] == 0.0


def test_critically_damped_spring_never_overshoots():
    cfg = SpringConfig(stiffness=180.0, damping_ratio=1.0)
    assert max_overshoot(cfg) == 0.0
    progress = [p for _, p in sample_transition(cfg, duration_s=2.0)]
    assert all(progress[i] <= progress[i + 1] for i in range(len(progress) - 1))


def test_overdamped_spring_settles_slower_than_critical():
    critical = SpringConfig(stiffness=180.0, damping_ratio=1.0)
    over = SpringConfig(stiffness=180.0, damping_ratio=2.0)
    assert settle_time(over) > settle_time(critical)


def test_settle_time_is_finite_and_positive():
    cfg = SpringConfig(stiffness=180.0, damping_ratio=0.7)
    t = settle_time(cfg)
    assert 0.0 < t < 5.0


def test_invalid_spring_config_rejected():
    with pytest.raises(ValueError):
        SpringConfig(stiffness=0.0, damping_ratio=0.7)
    with pytest.raises(ValueError):
        SpringConfig(stiffness=180.0, damping_ratio=0.0)
    with pytest.raises(ValueError):
        spring_progress(-0.1, SpringConfig())


def test_ease_in_out_cubic_endpoints_and_midpoint():
    assert ease_in_out_cubic(0.0) == 0.0
    assert ease_in_out_cubic(1.0) == 1.0
    assert ease_in_out_cubic(0.5) == pytest.approx(0.5)
    assert ease_in_out_cubic(0.25) < 0.25  # slow start
    assert ease_in_out_cubic(0.75) > 0.75  # fast finish
    with pytest.raises(ValueError):
        ease_in_out_cubic(1.5)


# --- animation: gesture state machine ---

def test_gaze_pinch_select_flow():
    m = GestureStateMachine()
    assert m.send("gaze_enter") == "gaze_hover"
    assert m.send("pinch_start") == "pinch_ready"
    assert m.send("pinch_end") == "selected"
    assert m.history == ["idle", "gaze_hover", "pinch_ready", "selected"]


def test_voice_can_confirm_without_gaze():
    m = GestureStateMachine()
    assert m.send("voice_confirm") == "selected"
    assert m.send("dismiss") == "dismissed"
    assert m.send("gaze_enter") == "gaze_hover"


def test_pinch_cancel_returns_to_hover():
    m = GestureStateMachine()
    m.send("gaze_enter")
    m.send("pinch_start")
    assert m.send("pinch_cancel") == "gaze_hover"


def test_illegal_gesture_transitions_rejected():
    m = GestureStateMachine()
    with pytest.raises(ValueError):
        m.send("pinch_start")  # no gaze hover yet
    m.send("gaze_enter")
    with pytest.raises(ValueError):
        m.send("dismiss")  # nothing selected yet
    assert m.state == "gaze_hover"


def test_gaze_timeout_returns_to_idle():
    m = GestureStateMachine()
    m.send("gaze_enter")
    assert m.send("timeout") == "idle"
    m.reset()
    assert m.state == "idle" and m.history == ["idle"]
