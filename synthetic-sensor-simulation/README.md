# Synthetic Sensor Simulation

A portfolio project for the **Nuro — Machine Learning Engineer, Sensor
Simulation** application (Req R-102928 / Greenhouse 8430558, Mountain
View, CA). It models the core of the role's work: generating synthetic
sensor data (camera image, lidar point cloud, radar returns) from one
shared 3D scene, applying physical sensor and weather effects, and
evaluating the synthetic data the way the role asks — for realism *and*
for utility against a downstream task, not reconstruction quality alone.

**All data is synthetic and seeded.** No real vehicle, sensor, or driving
data is used, and nothing here describes a real Nuro system. There is no
NeRF, no Gaussian splatting, no learned model, and no PyTorch: the
simulation is explicit ray casting and pinhole projection in plain
Python, so the pipeline behaviour can be tested end to end.

## Problem statement

An autonomy team needs sensor data for scenes that are rare, dangerous,
or unrecorded — but a simulator is only useful if its data is both
realistic and useful downstream:

- **Generation** — one 3D scene (vehicles, a pedestrian, a building,
  ground plane) drives three sensors at once, so the camera, lidar and
  radar agree about the world by construction.
- **Physics** — ray casting gives occlusion for free (the nearest hit
  wins); lidar intensity follows reflectance and a 1/r^2 falloff; radar
  power follows radar cross-section and a 1/r^4 falloff, with Doppler
  from each object's velocity.
- **Weather** — rain attenuates lidar intensity with range and drops
  returns; fog washes out camera contrast with distance.
- **Evaluation** — realism: the lidar range histogram is compared
  against a reference distribution. Utility: a clustering detector runs
  on the synthetic lidar alone and is scored with precision/recall
  against the true boxes.

## What is inside

```
sensor_sim/
  scene.py       3D scene: boxes with reflectance, radar cross-section,
                 velocity; seeded demo scene (urban intersection)
  geometry.py    Ray-box / ray-plane intersection (slab method)
  camera.py      Pinhole camera: depth buffer, Lambert shading, fog, noise
  lidar.py       Rotating lidar: azimuth/elevation sweep, intensity,
                 range noise, rain dropout
  radar.py       Per-object returns: range, azimuth, Doppler, RCS power,
                 occlusion check
  weather.py     Clear / rain / fog configs and their sensor effects
  evaluation.py  Range-histogram realism gap; clustering detector scored
                 vs ground truth (precision/recall)
run_demo.py      End-to-end demo: simulate all three sensors, evaluate
tests/           Pytest suite covering geometry, sensors, evaluation
```

## Run it

```bash
python3 run_demo.py
python3 run_demo.py --weather rain
python3 run_demo.py --weather fog
python3 -m pytest -q
```

## Results of a run (`python3 run_demo.py`, seed 7, clear)

```
Camera: 1608/3072 pixels hit a surface, mean depth 12.6 m
Lidar: 1484 points (7 elevations x 360 azimuths)
  density by 10 m band: [720, 382, 357, 24, 1, 0, 0, 0]
  histogram gap vs reference: 0.055
Radar: 5 returns
  veh-lead range 17.9 m  Doppler 6.05 m/s  power 1.000
  veh-cross range 26.4 m  Doppler -0.47 m/s  power 1.000
  ped-1 range 12.2 m  Doppler 0.30 m/s  power 0.443
  bldg-1 range 37.4 m  Doppler 0.06 m/s  power 1.000
  veh-parked range 30.6 m  Doppler -0.13 m/s  power 1.000
Downstream detector on synthetic lidar: precision 1.0, recall 1.0
(5/5 boxes, 9 clusters)
```

Rain (10 mm/h) drops the lidar to 1,438 points and detector recall to
0.8 (4/5 boxes) — the pedestrian, the smallest and faintest target, is
the first one lost. Fog leaves the lidar untouched (the fog model only
affects the camera) and darkens distant camera pixels.

## Honest limits

- **No learned rendering.** There is no NeRF, Gaussian splatting, or
  generative model here — the camera is a pinhole rasterizer with
  Lambert shading and the lidar/radar are ray casts. The README and the
  resume do not claim otherwise; this is a simulation-and-evaluation
  harness, not a research model.
- **The reference distribution is a stand-in.** The realism gap is
  measured against a fixed exponential-decay histogram, not recorded
  real lidar — so a small gap (0.055) says the synthetic scan has a
  plausible range profile, not that it matches Nuro's fleet data.
- **The detector is deliberately simple.** Single-linkage clustering
  with a 1.5 m link distance; 9 clusters for 5 boxes means some boxes
  split into two clusters, which the precision metric forgives. It is
  the downstream task being measured, not a perception stack.
- **Coarse scene, coarse sensors.** Boxes are axis-aligned, the camera
  is 64x48, and the lidar has 7 elevation channels. A real sensor
  simulation would use meshes, many more channels, and calibrated
  noise; the code is structured so each of those swaps in without
  changing the evaluation.
- **No real sensor data.** Every number above comes from the seeded
  demo scene, not from a vehicle log.
- **Two bugs the tests caught during the build:** a 5-degree azimuth
  grid left same-vehicle points too far apart for the detector to
  cluster anything (fixed by moving to 1-degree steps), and the fog
  test first assumed fog would shrink the shade spread, when the model
  only darkens distant pixels (fixed to assert the mean shade falls).

## Tests

`hidden_files/nuro-venv/bin/python -m pytest tests/ -q` in
`projects/synthetic-sensor-simulation/`: **20 passed, 0 failed** —
geometry (7), sensors (8), evaluation (5).
