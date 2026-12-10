# AV Data Labeling Pipeline

A portfolio project for the **General Motors — ML Systems Engineer, Data
Labeling Engineering, Early Career** application (Req JR-202619939,
Sunnyvale, CA). It models the core of the role's work: a hybrid
human/machine data-labeling pipeline that turns raw autonomous-vehicle
camera frames into reliable training data for perception models.

**All data is synthetic and seeded.** No real vehicle, sensor, or driving
data is used, and nothing here describes a real GM system. The routing,
active-learning, QA, and dashboard logic is plain Python (standard library
only, plus pytest for tests) so the pipeline behaviour can be tested end
to end.

## Problem statement

An AV team needs labeled training data at foundation-model scale, but
human-only labeling is too slow and model-only labeling is too unreliable:

- **Pre-labeling + autolabeling** — a model proposes boxes with a
  confidence per box. High-confidence frames ship as-is; mid-confidence
  frames go to a human for review; low-confidence frames are labeled by a
  human from scratch. Thresholds are explicit inputs so the tradeoff is
  measurable.
- **Active learning** — the next labeling batch is the frames the model is
  least sure about (lowest mean confidence), so each human hour teaches the
  model the most. Empty predictions rank first: no boxes may mean a missed
  object.
- **Auto-QA** — every frame must pass box-validity (inside the frame,
  minimum size, known class), duplicate detection (same class, IoU ≥ 0.8),
  coverage (no empty frames shipped silently), and inter-labeler agreement
  (same class, IoU ≥ 0.5) before it reaches training data.
- **Efficiency dashboard** — the numbers an ML team watches: auto-accept
  rate, share of frames needing a human, QA pass rate, labeling hours
  saved versus labeling everything by hand, and frames per human hour.

## What is inside

```
labeling/
  records.py         Frame / Box records, IoU, seeded synthetic frames
  autolabel.py       Pre-label routing: auto-accept / human-review / human-label
  active_learning.py Uncertainty sampling for the next labeling batch
  autoqa.py          Auto-QA: validity, duplicates, coverage, agreement
  dashboard.py       Efficiency metrics and the dashboard report
  pipeline.py        End-to-end run: route -> active learning -> QA -> dashboard
run_demo.py          End-to-end demo: 120 frames through the pipeline
tests/               Pytest suite covering records, routing, active learning,
                     auto-QA, dashboard, and the full pipeline
```

## Run it

```bash
python3 run_demo.py
python3 -m pytest tests/ -q
```

## Demo results (120 synthetic frames, seed 7)

- 379 boxes across 120 frames; routing: 10 auto-accept, 23 human-review,
  87 human-label (auto-accept rate 8.3%)
- Active-learning batch of 20 frames, mean uncertainty 0.384, spread
  across all four scenes (urban-day, highway-day, urban-night,
  suburban-rain)
- Auto-QA: 120/120 frames passed (100.0% pass rate)
- Human time 568.0 min vs 720.0 min baseline — 21.1% saved;
  12.7 frames per human hour

## Scene semantics & edge-case mining (added Dec 10, 2026)

The Uber AV Labs Machine Learning Engineer I - Semantics role (req 305884,
Sunnyvale, CA) adds rich semantics to driving data and mines long-tail
edge cases for the L4 data lake. `labeling/semantics.py` models that layer
on the same synthetic frames: rule-derived scene tags (adverse conditions,
night/rain, dense scenes, vulnerable road users, mixed-agent scenes,
small objects, low-confidence objects, possible occlusion from cross-class
IoU), a transparent edge-case score (class rarity, model uncertainty,
density, adverse conditions), top-k long-tail mining, and a scene-balanced
slice picker so common scenes cannot crowd out night/rain data.

Demo numbers (120 synthetic frames, seed 7): 60 adverse-condition frames,
92 with vulnerable road users, 28 dense, 10 possible-occlusion; the top
mined edge case is frame-0010 (urban-night, score 0.6985). Tags are
rule-derived from box geometry and scene labels -- no learned model, no
real driving data, no computer-vision or robotics claim.

```bash
python3 -m pytest tests/ -q   # 29 tests, incl. tests/test_semantics.py
```
