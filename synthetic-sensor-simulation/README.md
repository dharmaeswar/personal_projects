# Synthetic Sensor Simulation

A portfolio project for the **Nuro — Machine Learning Engineer, Sensor
Simulation** application (Greenhouse 8430558 / R-102928, Mountain View CA).
It models the core of the role's work: generating synthetic sensor data
(photorealistic-style camera images, lidar point clouds, radar returns)
for an autonomous-driving scene, and then answering the role's two
evaluation questions — is the synthetic data realistic, and is it useful
for a downstream task?

**All data is synthetic and seeded.** No real vehicle, sensor, or driving
data is used, and nothing here describes a real Nuro system. The sensor
models are plain Python ray-casting, not NeRF or Gaussian splatting: the
camera is a pinhole rasterizer, the lidar is a ray-cast sweep, and the
radar is a per-object return model. The README says so plainly because
the project demonstrates the simulation-and-evaluation workflow, not a
claim of production neural rendering experience.

## Problem statement

A sensor-simulation team needs synthetic data that can stand in for real
recordings:

- **Generation** — one seeded scene (an urban intersection: two vehicles,
  a pedestrian, a building wall, a parked car) rendered through three
  sensors at once: camera, lidar, radar.
- **Physical sensor response** — ray casting and ray tracing with
  reflectance and 1/r^2 lidar intensity falloff, 1/r^4 radar power from
  radar cross-section, Doppler from object velocity, weather and
  occlusion effects, and sensor-specific noise models (Gaussian range /
  intensity noise, range-dependent lidar dropouts in rain).
- **Evaluation** — realism measured as the gap between the synthetic
  lidar range histogram and a seeded reference distribution, and utility
  measured by running a downstream detector on the synthetic lidar and
  scoring it with precision and recall against the true boxes, rather
  than judging reconstruction quality alone.

## What is inside

```
sensor_sim/
  geometry.py    Ray-box and ray-plane intersection (slab method),
                 vectors, face normals — the only intersection code
  scene.py       Box / Scene, plus the seeded demo intersection scene
  camera.py      Pinhole camera: ray per pixel, depth buffer, shade
                 from reflectance and sun angle, fog contrast, noise
  lidar.py       Rotating sweep: nearest-hit ray cast, intensity from
                 reflectance with 1/r^2 falloff and weather
                 attenuation, Gaussian range noise, rain dropouts
  radar.py       Per-object returns: range, azimuth, Doppler radial
                 velocity, power from RCS with 1/r^4 falloff,
                 occlusion hides objects behind nearer boxes
  weather.py     Clear / rain / fog configs and their sensor effects
  evaluation.py  Range histograms, histogram gap vs reference,
                 point density by band, clustering detector scored
                 with precision/recall against the true boxes
run_demo.py      End-to-end demo: simulate all three sensors on one
                 scene, print the realism and utility numbers
tests/           Pytest suite covering geometry, camera, lidar, radar,
                 weather effects, and the evaluation metrics
```

## Run it

```bash
python3 run_demo.py                  # clear weather, seed 7
python3 run_demo.py --weather rain   # rain: fewer lidar points
python3 run_demo.py --weather fog    # fog: darker, shorter-range camera
python3 -m pytest tests -q           # 20 tests
```

No third-party dependencies: standard library only (`requirements.txt`).

## Results (seed 7, clear weather)

```
Camera: 1608/3072 pixels hit a surface, mean depth 12.6 m
Lidar: 4423 points (10 elevations x 720 azimuths)
  density by 10 m band: [1440, 1503, 731, 76, 673, 0, 0, 0]
  histogram gap vs reference: 0.052
Radar: 5 returns
     veh-lead range  18.1 m  Doppler  5.97 m/s  power 1.000
    veh-cross range  26.3 m  Doppler -0.45 m/s  power 1.000
        ped-1 range  12.5 m  Doppler  0.30 m/s  power 0.443
       bldg-1 range  37.3 m  Doppler -0.09 m/s  power 1.000
   veh-parked range  30.8 m  Doppler  0.07 m/s  power 1.000
Downstream detector on synthetic lidar: precision 1.0, recall 1.0 (5/5 boxes, 5 clusters)
```

Rain drops lidar returns and fog darkens distant camera pixels, as the
tests pin down. The reference histogram is a seeded exponential-decay
stand-in for a recorded scan, so the 0.052 gap measures closeness to
that stand-in, not to real sensor data.

## What this does not claim

- No NeRF, Gaussian splatting, or generative-model rendering. The camera
  is a ray-cast rasterizer; the lidar and radar are geometric models.
- No real sensor data, no Nuro data, no production autonomy stack.
- No research publications. The evaluation mirrors the role's stated
  method (downstream-task metric, not reconstruction quality alone) on a
  toy detector, and the numbers above are demo outputs, not benchmarks.
