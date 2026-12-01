# Simulation Synthetic Data Pipeline

Seeded synthetic-data pipeline for simulation-driven ML: sample scenes,
render analytic depth + segmentation frames, gate every frame, check the
label distribution, and export a versioned, checksummed dataset that an ML
workflow can train on and reproduce from its manifest alone.

Built as the role-matching project for the Apple **Simulation Synthetic
Data Engineer, Special Projects (200697191)** application.

## What it does

- **Scene sampling** (`synthdata/scene.py`) — seeded sampler over object
  classes (vehicle, pedestrian, cyclist, barrier, sign), positions, sizes,
  depths, weather and lighting. Same seed → same scenes, always.
- **Analytic render** (`synthdata/render.py`) — each scene becomes a depth
  map, a segmentation mask and bounding boxes. Nearer objects occlude
  farther ones (painter's algorithm).
- **Validation** (`synthdata/validate.py`) — per-frame schema checks
  (shapes, class ids, bbox bounds, finite non-negative depth) plus a
  dataset gate: label balance, weather/lighting coverage, depth stats,
  and a drift check against a reference label distribution.
- **Export** (`synthdata/export.py`) — frames as JSONL plus a manifest
  with dataset version, seed, frame count and SHA-256 checksums; a
  verifier re-checks the checksums so a corrupt export is caught.
- **Pipeline** (`synthdata/pipeline.py`) — one call,
  `run_pipeline(n_frames, seed, config, out_dir)`, runs sample → render →
  gate → export.

## Run

```bash
pip install -r requirements.txt
python run_pipeline.py                 # 50 frames, seed 42, into output/synth-sim-v1
python run_pipeline.py --frames 200 --seed 7 --out-dir output/run-7
python -m pytest -q
```

## Results (seeded, reproducible)

- 50 frames, seed 42: **0 invalid frames, 0 drift flags**.
- Class pixel share (seed 42): background 0.7292, vehicle 0.0639,
  pedestrian 0.0398, cyclist 0.0541, barrier 0.0674, sign 0.0457.
  Weather split 12 fog / 9 clear / 14 overcast / 15 rain; lighting 18
  dusk / 19 day / 13 night; object depths 2.09–59.7 m, mean 29.82 m.
  Shares move with the seed, which is the point — the gate reports the
  distribution instead of assuming it.
- Export round-trips exactly (depth, mask, bboxes identical after
  JSONL write + read); a tampered frames file fails the checksum check.

## Honest limits

- The render is **analytic, not photorealistic**: objects are filled
  squares in a depth map and mask. No 3D graphics engine or game engine
  is used, and no photorealistic image is produced — that depth is a
  stated gap in the application, not a claim.
- Depths, weather and lighting are sampled parameters, not measurements
  from a real sensor or simulator; the dataset is a stand-in for
  exercising the pipeline (generation, gating, distribution checks,
  versioned export), not training data for a production model.
- Python standard library + NumPy only; pytest for tests.

## Author

Solo work; Python, NumPy, pytest.
