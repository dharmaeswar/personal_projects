# Retail Equity Smart Order Router & Risk Monitor

A Python model of the pieces behind a retail equity order-routing desk:
multi-venue smart order routing, pre-trade risk checks, real-time
monitoring, and routing experiments — the work Virtu's Risk Management
team does routing retail equity orders to market.

Built for the Virtu Financial — Electronic Trading Engineer application
(Greenhouse job 8880734002, New York, Nov 2026): the role supports live
risk systems, routes retail equity orders, runs retail routing
experiments, and monitors automated trading infrastructure in real time.
The JD's core stack is Python, large datasets in SQL, US equity market
structure (venues, smart order routing, order types, trade reporting),
with Java/C++ and statistical analysis as pluses.

**All data is synthetic and seeded deterministically.** No real market
data, orders, venues or positions are used, and nothing here is a claim
about any real institution.

## What it does

- **Venues & quotes** (`router/venues.py`) — five synthetic venues
  (NYSE, NASDAQ, BATS, IEX, dark pool) with take fees, rebates and
  latency; NBBO construction that ignores crossed quotes; stale-quote
  detection for the monitoring view.
- **Pre-trade risk** (`router/risk.py`) — notional and quantity caps,
  fat-finger price checks against a reference price, per-symbol
  position limits, a daily notional cap, and a kill switch that halts
  all routing. Fills are booked back into positions and daily notional.
- **Smart order router** (`router/router.py`) — dark-pool midpoint
  fills first for price improvement, then best price across lit venues,
  then lowest take fee, then latency; splits a parent order across
  venues when displayed size runs out; respects limit prices; reports
  fill rate, VWAP and volume-weighted fees.
- **Monitoring** (`router/monitor.py`) — fill rate, reject counts,
  per-venue fills, average and p95 latency, with WARN/CRITICAL alerts
  when fill rate, rejects, stale quotes or latency cross thresholds.
- **Routing experiments** (`router/experiments.py`) — A/B test
  dark-first vs lit-only routing on the same seeded order flow and
  report fill rate, VWAP vs arrival mid, and fees.

## Demo result (seed 7)

```bash
python run_demo.py
```

- NBBO ACME: 100.00 x 100.01 (mid 100.01).
- Buy 1,200 shares, limit 100.05: risk checks pass; 1,200 filled across
  DARK (midpoint 100.01) and NASDAQ, VWAP 100.0100, fees 0.13 bps.
- Fat-finger order (limit 120.00 vs reference 100.01) rejected.
- Experiment, 40 seeded orders: dark-first fill rate 100%, VWAP vs mid
  0.1 bps, fees 0.10 bps; lit-only fill rate 100%, VWAP vs mid -0.3 bps,
  fees 0.22 bps.

## Run it

```bash
pip install -r requirements.txt   # pytest only; runtime is stdlib
python -m pytest tests -q         # 32 tests, all passing
python run_demo.py
```

## Files

- `router/` — `venues.py`, `risk.py`, `router.py`, `monitor.py`,
  `experiments.py`, `__init__.py`
- `tests/` — 5 test modules, 32 tests
- `README.md`, `requirements.txt`, `run_demo.py`

## Honest limits

- Quotes, fills and venues are simulated on synthetic data; there is no
  live venue connectivity, no FIX protocol, and no real order flow.
- The router is single-threaded and in-memory; the JD's around-the-clock
  production support is a work pattern, not a claim in this code.
- SQL is used in the author's job history (large-dataset SQL at LSEG and
  Community Dreams Foundation), not in this project — the project models
  routing logic in Python, the JD's primary language.
- Java/C++ are pluses in the JD, not requirements: Java is verified in
  the author's history (Spring Boot at AMDOCS) and is on the resume;
  C++ is not verified and is flagged as a gap in the application notes.

## Update Dec 13, 2026 — systematic equity screening

Added `router/systematic.py` for Franklin Templeton Systematic Equity
Analyst Req 869864: a quantitative value screen with a fundamental
exclusion overlay on synthetic seeded securities. It excludes names on
low operating-earnings purity, weak balance sheet (leverage, interest
coverage), high business risk, or non-positive operating earnings
yield; ranks survivors by a value/quality composite; builds capped
portfolio weights; and reports sector attribution and rebalance trades
(including full exit of excluded names). 6 new tests in
`tests/test_systematic.py`; 38 tests pass in total
(`PYTHONPATH=. pytest tests -q`). Synthetic data only — no real
securities, portfolios, or investment advice.
