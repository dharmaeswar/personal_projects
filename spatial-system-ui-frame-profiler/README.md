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
- **Animation** (`spatial_ui/animation.py`) — spring-physics panel
  transitions (damped harmonic oscillator: underdamped springs overshoot
  and ring, critically damped settle without overshoot) sampled at the
  90 Hz render rate, plus a cubic ease curve and a gaze / pinch / voice
  gesture state machine with illegal transitions rejected. A 180 N/m,
  damping 0.7 spring settles in 0.522 s with 4.6% overshoot; damping 1.0
  settles in 0.556 s with no overshoot.

## Run it

```bash
pip install -r requirements.txt   # pytest only; the library is stdlib-only
python -m pytest -q
python run_demo.py scenes/home-view.json 0 0 -1.5
python run_specs_demo.py scenes/home-view.json   # Specs device/mobile/cloud + anchors
python -c "from spatial_ui.animation import SpringConfig, settle_time, max_overshoot; c = SpringConfig(damping_ratio=0.7); print(settle_time(c), max_overshoot(c))"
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

## Specs extension (Dec 7, 2026 — Snap Software Engineer, C++, Specs, R0047693)

The Specs role is device + mobile app + cloud, not a headset alone, so
two modules were added for it:

- **Device / mobile / cloud delivery** (`spatial_ui/specs_device.py`)
  — `SpecsFeature` + `deliver_feature`: a feature (e.g. placing a Lens
  in the room) is delivered across the glasses, the companion mobile app
  and the cloud, each against its own latency budget, with deterministic
  cloud-fetch retries (fixed 50 ms backoff, capped by `max_retries`) and
  a motion-to-photon figure for the photon path. `specs_profile`
  re-checks a scene against standalone-glasses budgets: 60/90 Hz frame
  budgets with a 2.5 W sustained power limit, so a scene that fits the
  90 Hz headset budget can still fail the glasses power budget — a
  12-panel scene draws 4.22 W and does not fit.
- **Spatial anchor store** (`spatial_ui/anchor_store.py`) — `AnchorStore`:
  pin content to 3D positions with embeddings and tags; filtered lookup
  (by tag, surface, or distance — the SQL/NoSQL query shape) and
  cosine-similarity nearest-neighbour search (the vector-DB shape), plus
  a JSON file round-trip. The store is a dict plus a JSON file, not
  PostgreSQL, DynamoDB or Pinecone; it models their query semantics so
  the logic is testable offline.

`run_specs_demo.py` runs the whole Specs story end to end on
`scenes/home-view.json`: the 3-panel home view fits both the 60 Hz and
90 Hz glasses budgets (mean frame 5.07 ms, p95 5.15 ms, 1.97 W, 0
over-budget frames); a Lens-placement feature delivered across device /
mobile / cloud survives 1 failed cloud fetch and delivers in 81.0 ms
total (motion-to-photon 6.0 ms); the nearest anchor to (1, 0, 0) is
`sofa` at cosine 1.000, then `table` at 0.994.

Honest scope for the extension: the delivery timings are an analytic
cost model, not measurements on SnapOS or Specs hardware, and the code
is Python, not C++ — the author's C++ depth is studies-basis (BTech
coursework), stated plainly in the application notes.

## Tests

69 tests — 44 in `tests/test_spatial_ui.py`, 13 new in
`tests/test_specs_device.py` (delivery, retries, budgets, glasses
profiles) and 12 new in `tests/test_anchor_store.py` (insert/get/delete,
filtered lookup, vector search, JSON round-trip). All pass
(`python -m pytest -q`).
hit-testing (including occlusion and dwell selection), profiler math and
determinism, and the end-to-end report. All pass.

## Honest scope

This is a Python simulation of spatial-UI engineering problems, not a
visionOS app: it does not use Swift, SwiftUI, RealityKit, or ARKit, and
it runs no headset hardware. It models the same constraints the role
works with — layout ergonomics, gaze interaction, spring animation,
and the 90 Hz frame budget — with deterministic, testable code. The
gesture state machine models eye/hand/voice input as state transitions;
it does not read real eye-tracking or hand-tracking hardware.
