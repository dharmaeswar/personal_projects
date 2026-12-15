# Research Event Replay Framework

A research-technology toolkit for quant researchers: ingest raw exchange
tick data, store it in a columnar Parquet layout, replay it deterministically
through a simulation loop, slice and backtest it from Python, and schedule
the heavy jobs on a Slurm-style cluster queue.

Built as the role project for the DRW Software Engineer, Research Technology
application (high-throughput event-stream ingest, distributed HPC compute,
Python + C++ research tooling, Parquet/Arrow columnar data).

**All market data is synthetic and seeded.** No real exchange data, no real
trading, and no claim about any real firm, fund, or strategy is involved.

## What it does

| Module | What it mirrors | Behaviour |
|---|---|---|
| `replay/ingest.py` | Raw exchange data ingest | Seeded deterministic tick streams (trade/quote events, ns timestamps); CSV read/write with strict row validation |
| `replay/store.py` | Columnar data platform | Parquet with dictionary-encoded symbol/side columns and Snappy compression; symbol and time-range reads; measured compression ratio vs CSV |
| `replay/replay.py` | Simulation / replay loop | Merges many symbol streams into one strictly time-ordered event stream; deterministic tie-breaking; time-window slicing; trade-bar aggregation |
| `replay/backtest.py` | Research tooling | Momentum signal over bar closes, no-lookahead backtest, total return / Sharpe / max drawdown |
| `replay/execution.py` | Agency execution analytics | TWAP/VWAP child-order slicing, participation-capped fills against replayed bars, implementation shortfall vs arrival, VWAP slippage, square-root-law market-impact estimate |
| `replay/algo_selection.py` | Broker-algo selection | TWAP / VWAP / POV / implementation-shortfall schedules on the same parent order and bars, ranked by total expected cost (shortfall + impact); per-asset-class profiles (equity, FX, bond, futures); crowd benchmark percentile against seeded peer executions |
| `replay/scheduler.py` | HPC job scheduling (Slurm-style) | FIFO queue, CPU/memory accounting, jobs wait when the cluster is full, bounded retries on failure |
| `cpp/ingest_core.cpp` | Throughput-critical C++17 core | Allocation-light parse loop over raw tick CSVs; per-symbol counts, volume, min/max price; bad rows counted, never silently dropped |

## Quick start

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest tests/ -q
.venv/bin/python run_demo.py
```

Demo run (10,000 synthetic ticks, 2 symbols): CSV + Parquet written,
Parquet read back, 10,000 events replayed in order, one-millisecond bars built,
momentum backtest run, TWAP agency execution simulated (10,000-share buy with
implementation shortfall, VWAP slippage and impact estimate), one Slurm-style
job scheduled and completed.

**Update, Dec 2026 (UBS — Global Markets, Agency Quantitative Research
application):** added `replay/execution.py` — the agency execution analytics
above — plus its tests and a demo execution run, for a role built around
back-testing/simulation environments and execution research.

**Update, Dec 2026 (Bloomberg — Senior Quant Analyst, Trading Decision
Tools application):** added `replay/algo_selection.py` — broker-algo
selection and comparison (TWAP / VWAP / POV / implementation-shortfall),
ranked by total expected cost, with per-asset-class profiles and a
crowd-benchmark percentile, plus its tests and a demo comparison run,
for a role built around TCA, broker-algo selection tools, market impact
and trading optimizations across equities, FX, bonds and futures.

## Design notes

- **Determinism:** the replay engine merges streams with a heap keyed on
  (timestamp, stream order), so the same input always replays in the same
  order. A researcher can reproduce a run exactly.
- **Columnar storage:** symbols and sides are dictionary-encoded and the
  file is Snappy-compressed; the demo measures the real compression ratio
  against the raw CSV instead of claiming one.
- **No look-ahead:** the backtest only ever trades the return *after* the
  bar that produced the signal.
- **Scheduling:** jobs larger than the cluster are rejected at submit time;
  a failed job retries up to its `max_retries`, then fails for real.
- **C++ core:** compiled and exercised by `tests/test_cpp.py` (skipped
  automatically when no C++ compiler is present); bad rows make the
  program exit non-zero instead of being silently skipped.

**Update, Dec 15, 2026 (Amplitude — Software Engineer II, Session Replay
application):** added `replay/session_replay.py` — a synthetic session-replay
event model: snapshot + incremental capture events (mutation/mouse/scroll/
input/navigation/console/network), privacy masking of sensitive inputs,
ingest quarantine for unplayable streams, deterministic player state
reconstruction at any timestamp (seek), semantic timeline moments (rage
click, dead click, error, network 5xx, long pause), capture fidelity /
playability measurement, session-list filters and keyword search,
deterministic evidence summaries, and stable collection share tokens.
9 new tests (`tests/test_session_replay.py`); full suite 56 passed.
Honest scope: backend event-processing model in Python on synthetic data —
no React/TypeScript, rrweb, or real browser capture is claimed.
