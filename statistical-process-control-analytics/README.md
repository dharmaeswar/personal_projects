# Statistical Process Control Analytics

A Python toolkit for factory Statistical Process Control (SPC): X-bar/R
control charts, Western Electric run rules, and process capability
(Cp/Cpk, Pp/Ppk) over measurements stored in SQLite. Built as a
portfolio project for a Software Application Development Engineer role
in semiconductor manufacturing (factory automation and SPC).

All data is synthetic and seeded; nothing here describes a real factory,
machine, or production run.

## Problem statement

A factory automation team needs to know, from routine measurements,
whether a process is stable and whether it can hold specification. Raw
readings alone do not answer that: a process can drift slowly inside
specification for days, and a single out-of-spec reading does not say
whether the process or the measurement moved. SPC answers both
questions with control charts (is the process stable?) and capability
indices (can it hold spec?).

## What it does

- **Control charts** (`spc/charts.py`) — subgroup means and ranges,
  X-bar/R centre lines and control limits from standard A2/D3/D4
  constants, and out-of-control subgroup detection.
- **Run rules** (`spc/rules.py`) — Western Electric rules 1–4 over
  subgroup means: beyond 3 sigma, 2-of-3 beyond 2 sigma, 4-of-5 beyond
  1 sigma, 8 on one side of the centre line.
- **Capability** (`spc/capability.py`) — Cp, Cpk, Pp, Ppk against
  specification limits, with a within-subgroup sigma estimate from
  R-bar/d2 and an overall sigma from the full sample.
- **Storage** (`spc/store.py`) — SQLite tables for lots and
  measurements, with subgroup retrieval in order.
- **Reports** (`spc/report.py`) — one analysis dict per lot plus a
  plain-text one-page report.

## Layout

```
spc/
  charts.py      X-bar/R limits, out-of-control detection
  rules.py       Western Electric rules 1-4
  capability.py  Cp/Cpk, Pp/Ppk
  store.py       SQLite lots + measurements
  report.py      analyse() + text_report()
run_demo.py      seeds 25 synthetic subgroups, prints the report
tests/           21 pytest tests
```

## Run it

```bash
pip install -r requirements.txt
python run_demo.py
pytest -q
```

The demo seeds a wafer-thickness lot (spec 740–760 microns) with a
deliberate +4 micron shift in the last 5 subgroups; the report shows
the X-bar chart going out of control and Western Electric rules firing,
while Cp stays high and Cpk drops — the signature of a stable-capable
process that has shifted off centre.

## Supplier Quality analytics (added Dec 17, 2026, Boston Scientific Data Scientist III 638884)

`spc/supplier_quality.py` scores suppliers for Supplier Quality BI:
defect PPM, lot reject rate, on-time rate, overdue CAPA aging and a
transparent 0-100 risk score with tier and recommended action.
`dashboard_rows()` emits flat Power BI-ready rows, riskiest first.
5 new tests; 26 total passing. Synthetic data only.
