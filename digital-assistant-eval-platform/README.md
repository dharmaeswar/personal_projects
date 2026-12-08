# Digital Assistant Eval Platform

An evaluation platform for a conversational AI digital assistant — the kind
of system a Data Scientist builds for a next-generation AI assistant that
answers questions, executes tasks, and gives vehicle reports on mobile and
in-vehicle infotainment (IVI). It answers the harder questions: is the
assistant giving good answers and completing tasks successfully, are the
measurements right, and what is it worth to the business?

Built as the role project for a **Ford — Data Scientist, AI (Digital Cabin)**
application (req 73608). All conversations, users, and scores are synthetic
and seeded; nothing here is real Ford data, real user utterances, or a real
model output. Python standard library only — pytest is the only dev
dependency.

## The problem

An assistant that sounds fluent can still fail quietly: it invents a
figure, takes the wrong action, or stops halfway through a multi-turn task
— and a single offline score will not catch it. Four things go wrong
without an evaluation layer: nobody knows if answers are grounded, nobody
knows if the automated judge agrees with human reviewers, nobody knows
which intents break most, and leadership gets a naive correlation dressed
up as business impact. This project is that layer.

## What it does

- **Ground-truth eval sets** (`assistant_eval/dataset.py`) — 48 seeded
  multi-turn conversations across 8 intents (vehicle report, charging,
  warranty, connectivity, navigation, climate, service scheduling,
  account), each with the ground-truth facts, the expected action, and
  human-review labels. Split by conversation id into 36 dev / 12 test so
  no conversation leaks across the split.
- **LLM-as-judge, calibrated** (`assistant_eval/judge.py`) — a deterministic
  rubric stand-in for an LLM-as-judge: fact coverage, invented-figure
  detection, and helpfulness, scored against ground truth. Calibration
  compares judge pass/fail calls with human labels (agreement, Cohen's
  kappa, expected calibration error) so the team fixes the evaluation when
  judge and humans disagree.
- **Intent taxonomy from real utterances** (`assistant_eval/intents.py`) —
  TF-IDF + cosine-similarity clustering builds the taxonomy from what
  users actually say, with a sentiment lexicon and failure analysis that
  ranks intents by failure rate.
- **Conversational metrics** (`assistant_eval/tasks.py`) — task success
  rate, containment, support deflection, multi-turn completion, plus retry
  and abandonment rates and an offline-vs-online gap check: if the offline
  score says the assistant is fine but users keep retrying, the evaluation
  is wrong, not the score.
- **Business impact without the selection-bias trap** (`assistant_eval/impact.py`) —
  propensity stratification by prior support contacts and tenure compares
  like with like, next to the naive treated-vs-untreated difference.
- **Regression gates** (`assistant_eval/report.py`) — every prompt/model
  update runs the same checks on the held-out test set and compares with
  `baseline.json`; a regression fails the gate so a worse model never ships
  on a good-looking score.

## Run it

```bash
python3 run_eval.py
```

## Seeded results (the demo run, reproducible with seed 7)

The seeded model under test is deliberately faulty in about 1 in 3
conversations, so the gate catches it instead of passing it:

- Held-out test set (12 conversations): mean judge score 0.506,
  hallucination rate 0.333 — the judge flagged invented figures in 4 of
  12 test answers.
- Judge vs human review: agreement 0.75, Cohen's kappa 0.526, ECE 0.257.
- Task success 0.583, containment 0.583, support deflection 0.583;
  retry rate 0.667 and abandonment 0.417 on the test set — the offline
  score and real user behaviour disagree by a 0.25 gap, which the report
  surfaces instead of hiding.
- Intent taxonomy: 18 clusters from 48 utterances; worst intents are
  account (0.500 failure rate) and vehicle report (0.333).
- Business impact (240-user panel, planted effect −0.8 support contacts
  and +0.06 conversion): naive estimate −0.335 contacts / +0.083
  conversion understates the effect; the stratified estimate recovers
  −0.603 contacts / +0.134 conversion — closer to the planted truth.

## Tests

```bash
python3 -m pytest tests -q
```

**29 tests pass, 0 fail**, covering the dataset and split, the judge and
its calibration, clustering and failure analysis, the conversational
metrics, the impact estimate, and the regression runner.
