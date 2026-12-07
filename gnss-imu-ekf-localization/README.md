# GNSS/IMU Error-State EKF Localization

A portfolio project for the **Caterpillar — Autonomy Positioning Engineer**
application (Req R0000395606, Irving, TX). It models the core of the role's
work: estimating a vehicle's position by fusing GNSS fixes with IMU data
in an error-state Extended Kalman Filter, rejecting bad GNSS fixes, riding
through a GNSS outage on inertial data alone, and smoothing the result
with a small pose-graph pass.

Updated Dec 7, 2026 for the **Caterpillar — Senior Autonomy Positioning
Engineer** application (Req R0000395608, Irving, TX): added the vehicle
dynamics and coordinate-frame module (`localization/vehicle_dynamics.py`)
— a kinematic bicycle model (physics-based vehicle modeling) plus
ENU/body/NED frame transforms, the Senior JD's extra requirements. The
filter, smoother, and validation are unchanged.

**All data is synthetic and seeded.** No real vehicle, sensor, or driving
data is used, and nothing here describes a real Caterpillar system. There
is no ROS, no real GNSS/IMU hardware, no C++, and no production
localization stack: the filter, smoother, and validation are plain Python
(NumPy) so the estimation behaviour can be tested end to end.

## Problem statement

An autonomy stack must know where the vehicle is at all times, but neither
sensor does the job alone:

- **GNSS** gives absolute position at 1 Hz with ~1.5 m noise, and it
  sometimes gives grossly wrong fixes (multipath) or nothing at all
  (an 8 s outage in this demo).
- **IMU** gives high-rate motion (100 Hz gyro + accelerometer) but drifts:
  its biases integrate into position error within seconds.
- **Fusion** must therefore propagate on the IMU, correct on GNSS, distrust
  fixes that disagree with the filter (innovation gating), and keep a
  covariance so the estimate's own uncertainty is visible.

## What is inside

```
localization/
  trajectory.py  60 s ground truth: 5 m/s, straight + constant-rate turn
                 + straight; true position/velocity/yaw/acceleration
  sensors.py     Seeded IMU (100 Hz, bias + noise) and GNSS (1 Hz, noise,
                 8 m outliers, 40-48 s outage)
  ekf.py         Error-state EKF: nominal state [p, v, yaw, gyro bias,
                 accel bias]; 8-state error propagation; GNSS update with
                 chi-square (NIS) outlier gating at 9.21
  smoother.py    Pose-graph Gauss-Newton smoother over 1 Hz EKF nodes:
                 odometry edges + accepted-GNSS prior edges
  metrics.py     RMSE / mean / p95 / max / final error, outage drift
  vehicle_dynamics.py  Kinematic bicycle model (wheelbase 2.8 m) +
                 ENU/body/NED frame transforms + scripted drives
run_demo.py      End-to-end demo: build truth, sense, filter, smooth, report
tests/           Pytest suite (26 tests) covering trajectory, sensors,
                 filter accuracy, outlier rejection, outage, smoother,
                 bicycle model, and frame transforms
```

## Run it

```bash
pip install -r requirements.txt
python3 -m pytest tests/ -q
python3 run_demo.py
```

## Demo results (`python3 run_demo.py`, seed 7)

```
Route: 60 s, 5 m/s, straight + constant-rate turn + straight
IMU 100 Hz (gyro bias 0.002 rad/s, accel bias [0.03, -0.02] m/s^2);
GNSS 1 Hz, sigma 1.5 m
GNSS outage: 40-48 s (no fixes)
EKF position RMSE: 1.064 m | mean 0.964 m | p95 1.796 m | max 2.409 m | final 0.741 m
Worst error inside GNSS outage: 2.409 m
GNSS fixes: 53 (5 outliers planted) | accepted 48 | rejected 5 | mean NIS 5.17
Pose-graph smoother, 1 Hz nodes: EKF RMSE 0.870 m -> smoothed 0.836 m

Vehicle dynamics + frames (bicycle model, wheelbase 2.8 m)
10 s at 5 m/s, steering 0.1 rad: ends at (26.92, 34.26) m, yaw 1.792 rad, turn radius 27.91 m
ENU (3, 4) -> body at yaw 0.5: (4.55, 2.07); ENU (3, 4) -> NED (4.0, 3.0)
```

For reference, the raw GNSS fixes alone score 3.813 m RMSE at the fix
epochs (noise plus the planted outliers), so the fused estimate is about
3.6x more accurate than GNSS alone — and unlike GNSS alone it keeps
producing a position through the 8 s outage.

## Honest limits

- **Planar (2-D) model only.** The filter tracks horizontal position,
  velocity, yaw, and biases; there is no altitude, pitch, or roll, and no
  Earth-frame GNSS conversion — the JD's "position and altitude" scope is
  modelled in the plane only.
- **No SLAM, no map, no loop closure.** The smoother is a small
  pose-graph pass over EKF positions with GNSS priors, not a SLAM backend:
  no landmarks, no scan matching, no loop-closure detection.
- **No ROS, no C++.** The JD asks for production C++ and ROS experience;
  this project is a Python model of the estimation math, and the resume
  says so. C++ is claimed only on the studies basis already on record.
- **Filter consistency is imperfect.** Mean NIS is 5.17 where a perfectly
  consistent 2-dof filter would average ~2.0 — the filter is somewhat
  overconfident, mostly because the true accel bias (0.03, -0.02 m/s^2)
  sits outside the filter's initial 1-sigma bias uncertainty and is
  learned slowly. The gating still rejected all 5 planted outliers.
- **The smoother's gain is small** (0.870 m to 0.836 m node RMSE) because
  the EKF already used the same GNSS fixes; it mainly trims outage drift
  rather than transforming the result.
