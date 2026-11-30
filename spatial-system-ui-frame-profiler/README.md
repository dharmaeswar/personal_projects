# Spatial System UI Frame Profiler

A Python toolkit for validating and profiling the system UI of a
spatial-computing headset (visionOS-style): panels floating in 3D space,
gaze/pointer hit-testing, ergonomic layout validation, and frame-time /
latency / power / thermal budgets for a 90 Hz render loop.

Built as the role project for Apple's AR/VR Software Engineer — Spatial
System UI (Vision Products Software) role, whose description calls out
exactly this work: owning system experiences end to end, iterating with
designers, evolving the architecture system experiences are built on,
and profiling and tuning frame rate, latency, power, and thermals.

## What it does

- **Geometry** (`spatial_ui/geometry.py`) — 3D panels (centre, size, yaw),
  normals, corners, angular size and viewing angle from the headset.
- **Layout validation** (`spatial_ui/layout.py`) — a scene of panels
  checked against ergonomic rules: viewing distance 0.5–3.0 m, readable
  angular size, panels facing the viewer, no 3D overlap, comfortable
  eye elevation band. Errors block shipping; warnings are advisory.
- **Gaze hit-testing** (`spatial_ui/hit_test.py`) — ray-cast a gaze or
  pointer ray against panels; nearest hit wins (occlusion by distance);
  dwell-based selection needs N consecutive samples on one panel.
- **Frame profiler** (`spatial_ui/profiler.py`) — simulates the 90 Hz
  render loop: per-panel draw cost, gaze-sample cost, motion-to-photon
  latency, mean power, and temperature drift against a thermal limit.
  Reports mean/p95 frame time, over-budget (dropped) frames, and whether
  the scene throttles.
- **End-to-end pipeline** (`spatial_ui/pipeline.py`) — load a scene JSON,
  validate it, run a gaze hit-test, profile it, and emit a JSON report.

## Run it

```bash
pip install -r requirements.txt   # pytest only; the library is stdlib-only
python -m pytest -q
python run_demo.py scenes/home-view.json 0 0 -1.5
```

## Demo results

Home view (3 panels, 90 frames), gaze at the home panel:

```json
{
  "scene": "home-view",
  "panels": 3,
  "shippable": true,
  "layout_issues": [],
  "gaze_hit": {"panel": "home", "distance_m": 1.5, "local_x": 0.0, "local_y": 0.0},
  "frame_profile": {
    "frames": 90,
    "mean_frame_ms": 5.06,
    "p95_frame_ms": 5.15,
    "frame_budget_ms": 11.11,
    "over_budget_frames": 0,
    "mean_latency_ms": 6.53,
    "mean_power_w": 4.4,
    "peak_temp_c": 22.0,
    "throttled": false
  }
}
```

The `bad-layout.json` scene (a panel 0.3 m from the viewer plus two
overlapping panels) is correctly reported as not shippable, with
`min-distance` and `overlap` errors.

## Tests

32 tests (`tests/test_spatial_ui.py`), covering geometry, layout rules,
hit-testing (including occlusion and dwell selection), profiler math and
determinism, and the end-to-end report. All pass.
hit-testing (including occlusion and dwell selection), profiler math and
determinism, and the end-to-end report. All pass.

## Honest scope

This is a Python simulation of spatial-UI engineering problems, not a
visionOS app: it does not use Swift, SwiftUI, RealityKit, or ARKit, and
it runs no headset hardware. It models the same constraints the role
works with — layout ergonomics, gaze interaction, and the 90 Hz frame
budget — with deterministic, testable code.
