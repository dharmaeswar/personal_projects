# Edge CV Perception Benchmark

A portfolio project for the **Qualcomm — Machine Learning / Computer Vision
Engineer** application (Job 3100182, San Diego, CA). It models the core of
the role's work: stereo depth estimation, optical flow, visual odometry and
SLAM loop closure for robotics perception, plus an edge-budget profile of the
whole pipeline across memory, compute, power and bandwidth.

**All data is synthetic and seeded.** No real camera, vehicle, or Qualcomm
data is used, and nothing here describes a real Qualcomm system. There is no
PyTorch, TensorFlow, ONNX or OpenCV: the algorithms are implemented from
first principles in plain NumPy so each stage can be tested against known
ground truth end to end. The edge profile is an analytic energy model, not a
measurement on Snapdragon hardware.

## Problem statement

A robotics perception stack on a mobile/embedded platform must turn two
camera views into depth, track motion between frames, estimate where the
camera has moved, and recognise when it has returned to a known place — all
inside a tight power, memory and bandwidth budget:

- **Stereo depth** — a rectified stereo pair gives depth from disparity;
  block matching with sub-pixel refinement and a left-right consistency
  check keeps wrong matches out.
- **Optical flow** — Lucas-Kanade tracking measures per-point motion
  between frames, the input to visual odometry.
- **Visual odometry** — the same landmarks triangulated at two times give
  the camera's relative pose by rigid alignment, with outlier rejection
  so a few bad stereo matches cannot steer the pose.
- **SLAM loop closure** — patch descriptors recognise a revisited
  keyframe; the accumulated drift is spread back over the pose graph.
- **Edge profile** — each stage's MACs, DRAM traffic and peak memory are
  costed against a Snapdragon-class budget (2 W, 512 MB, 10 GB/s at 30 fps).

## What is inside

```
cvbench/
  geometry.py   Pinhole camera, DLT triangulation, reprojection error,
                Kabsch alignment, rectified stereo projection matrices
  scene.py      Seeded 3D scene (well-separated landmarks) and sub-pixel
                Gaussian-blob image rendering, blob detection
  stereo.py     SAD block matching, sub-pixel disparity refinement,
                left-right consistency check, depth from disparity
  flow.py       Iterative Lucas-Kanade sparse optical flow
  vo.py         Landmark visual odometry (robust Kabsch), patch descriptors,
                loop-closure scoring, pose-graph drift correction
  profile.py    Analytic edge-budget profiler (power / memory / bandwidth)
run_demo.py     End-to-end demo: depth, flow, odometry, loop closure, profile
tests/          Pytest suite (27 tests) covering every module
  clinical_visual.py  Synthetic clinical visual-analytics QC (below)
```

## Run it

```bash
pip install -r requirements.txt
python -m pytest tests/ -q
python run_demo.py
```

## Demo results (Dec 1, 2026)

- Stereo depth: 59 blobs matched, mean depth error **0.062 m** (scene depth 2–8 m)
- Optical flow: 60 points tracked, mean endpoint error **0.80 px** (median 0.38 px)
- Visual odometry: recovered translation **[-0.048, -0.002, -0.004] m** for a true +0.05 m camera move in x
- SLAM loop closure: raw drift 0.022 m corrected to **0.000 m**
- Edge profile @ 30 fps: 5.9 mW, 0.47 MB peak, 0.11 GB/s — all within budget

## Honest limits

- Synthetic scenes only: 60 Gaussian-blob landmarks, no real images, no
  texture, no occlusion handling beyond ray-free rendering, no learned
  model — no depth network, transformer, VLA/VLM or world model.
- The profiler is an analytic model (energy per MAC / per byte), not a
  hardware measurement; the 5.9 mW figure is a model output for this
  tiny 320x240 pipeline, not a device claim.
- Visual odometry uses known stereo correspondences and a small camera
  motion; it is a landmark-based demo, not a production SLAM system.

## Clinical visual-analytics QC (added Dec 22, 2026)

Added for an AbbVie Data Scientist (Computer Vision & Machine Learning)
application. `cvbench/clinical_visual.py` models the analytics shape of a
clinical-analytics role on seeded synthetic study images (72 images:
2 studies x 3 sites x 12; clean, dark, blurry and saturated variants):

- **Image-quality metrics** — mean brightness, contrast, Laplacian
  sharpness and saturated-pixel fraction per image.
- **Data-integrity quarantine** — five named QC rules (too dark, too
  bright, low contrast, blurry, saturated) with explicit thresholds;
  failing images are flagged before any analysis, never silently used.
- **ML-style quality score** — a logistic score from the metrics,
  evaluated against seeded usable/unusable labels with a confusion
  matrix (accuracy 1.0 on the seeded set; a demo check, not a model claim).
- **Study/site KPIs** — Tableau-ready rows and CSV export: QC pass rate
  (0.25 by construction), mean brightness, sharpness and quality score
  per study/site, plus a two-sample z statistic for mean comparisons.

All images are synthetic NumPy arrays. No real patient, trial, or AbbVie
data is used, and this is not a clinical or production system.
