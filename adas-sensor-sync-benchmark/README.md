# ADAS Sensor Sync Benchmark

A portfolio project for the **Qualcomm — Sr. ADAS Software Engineer** application (Req 446716245843, San Diego, CA). It models the core of the role's work: acquiring data from five sensors (IMU, GPS, camera, radar, LiDAR), each running on its own drifting clock, estimating and correcting each sensor's clock offset from shared sync pulses, aligning all samples onto one reference timeline, and benchmarking the whole pipeline the way a system team would.

**All data is synthetic and seeded.** No real vehicle, sensor, or driving data is used, and nothing here describes a real Qualcomm system. There is no live hardware, QNX, AUTOSAR, or vehicle bus: the acquisition, sync, and benchmarking logic is plain Python so the pipeline behaviour can be tested end to end.

## Problem statement

An ADAS stack fuses sensors that do not share a clock:

- **Acquisition** — each sensor samples at its own rate (IMU 200 Hz, GPS 10 Hz, camera 30 Hz, radar 20 Hz, LiDAR 10 Hz) and stamps frames with its own clock, which is offset from, and drifts against, the vehicle reference clock. Frames are also lost under load.
- **Time synchronisation** — a fusion result is only as good as the alignment behind it: a 12 ms camera offset is a whole frame at 30 Hz. Shared sync pulses (the PTP/PPS idea) let each sensor's offset and drift be estimated, then corrected.
- **Benchmarking** — the system team needs measured numbers, not claims: throughput per sensor, drop rate, and sync error before vs after correction, plus how much of the fused timeline is actually covered after alignment.

## What is inside

```
sensor_sync/
  acquisition.py  Synthetic multi-sensor streams: rates, offsets, drift,
                  jitter, dropped frames; the five-sensor ADAS default set
  sync.py         Offset/drift estimation from shared sync pulses (median
                  offset, least-squares drift), timestamp correction,
                  sync-error stats, interpolation onto a reference grid
  benchmark.py    End-to-end pipeline run: throughput, drop rate, sync
                  error before/after correction, per-sensor report
run_demo.py       End-to-end demo: acquire, estimate, correct, benchmark
tests/            Pytest suite covering acquisition, sync and benchmarking
```

## Run it

```bash
python3 run_demo.py
python3 -m pytest -q
```

## Results of a run (`python3 run_demo.py`, 10 s capture)

```
Acquired streams: IMU 1999/2000, GPS 100/100, camera 298/300, radar 200/200, LiDAR 99/100
Estimated clock errors (from shared sync pulses):
  imu      offset   3.79 ms (true  3.2) | drift 114.4 ppm (true 120) | residual mean |err| 0.57 ms
  gps      offset  -8.01 ms (true -8.5) | drift   2.0 ppm (true  40) | residual mean |err| 1.13 ms
  camera   offset  12.29 ms (true 12.0) | drift   8.2 ppm (true  90) | residual mean |err| 0.75 ms
  radar    offset  -4.45 ms (true -4.7) | drift  15.7 ppm (true  60) | residual mean |err| 0.61 ms
  lidar    offset   6.68 ms (true  6.1) | drift  78.9 ppm (true  75) | residual mean |err| 0.96 ms
Worst sync error across sensors: 15.05 ms before correction -> 3.73 ms after (4.0x better)
Frames: 2696/2700 (drop 0.148%) | pipeline 171,991 frames/s processed
Aligned-timeline coverage: 99.0–100.0% per sensor
```

## Honest limits

- **Drift estimates are jitter-limited.** The pulse-based drift estimate lands within ~80 ppm of the true drift in the demo run (GPS 2.0 vs 40 ppm, camera 8.2 vs 90 ppm); the tests bound the error at 150 ppm. At 1 ms-class timestamp jitter, a longer capture or more pulses is what tightens drift, not a better fit — the code says so in the test comments rather than hiding it.
- **Sync is modelled, not measured.** Offsets, drift, jitter and drops are configured per sensor and seeded; the estimator only ever sees sensor timestamps, never ground truth — but the ground truth itself is synthetic.
- **No embedded platform.** There is no QNX/AGL/Safe Linux target, no AUTOSAR middleware, no ISO 26262 process, and no C++ in this project; the Python model covers the acquisition, synchronisation, and benchmarking logic the JD asks for, and the resume is honest about that split.
- **No real sensor data.** The sample payloads are smooth synthetic signals (sine/cosine ramps) chosen so alignment can be checked, not recorded IMU/GPS/camera/radar/LiDAR data.

## Tests

19 tests, all passing (`python3 -m pytest -q` → `19 passed`): frame counts and rates, offset/drift recovery, correction cutting sync error, alignment coverage and signal tracking, benchmark counts, improvement factor, and report contents.

## Update Dec 16, 2026 — AI safety validation layer

For the Applied Intuition Systems Engineer, AI Safety Validation
application, `sensor_sync/safety_monitor.py` adds the safety-argument
view over corrected residuals: slice-based failure rates by sensor
and operating condition (out-of-distribution slices an aggregate
metric hides), Wilson score upper bounds on each slice's failure
probability (a small clean slice is not proven safe), a threshold
runtime monitor scored by measured detection and false-alarm rates
against labelled faults, and a release gate that blocks a candidate
whose slice bound exceeds the stated limit or regresses against the
baseline slice, with one plain-language reason per failing slice.
Synthetic residuals only; no real vehicle, perception, planning or
driving-model data, and no ISO/PAS 8800 / SOTIF claim. 6 new tests;
25 tests pass in total.
