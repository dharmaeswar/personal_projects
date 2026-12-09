# Low-Latency Bid Engine

A C++17 model of the hot path behind a programmatic ad-serving system
like FreeWheel's Buyercloud: auctions arrive, campaigns are checked for
targeting and budget, the highest bid wins, and every auction's latency
is recorded for the observability stack. Built as the role project for
the Comcast **Backend C++ Software Engineer (FreeWheel Buyercloud Ad
Serving, R449186)** application: the JD asks for compiled-language
systems work at scale, performance optimization, data modeling, a Linux
ecosystem, and an observability stack with on-call ownership.

All data is synthetic and generated in-process from a fixed seed. This
is **not** a real bidder, DSP, or exchange: it models the decision,
queueing, and measurement logic in portable C++ so the design can be
built, tested, and reviewed on any machine.

## What it does

| File | Role requirement it models |
|---|---|
| `src/auction.h` / `src/auction.cpp` | Bid decision — targeting check, price from base bid × pacing × quality, floor-price rejection, atomic budget reservation so spend never exceeds the daily budget |
| `src/ring_buffer.h` | Lock-free single-producer / single-consumer ring buffer between intake and each worker — no locks on the hot path |
| `src/engine.h` / `src/engine.cpp` | Worker-thread engine — round-robin intake across per-worker queues, highest bid wins, only the winner's price is reserved (losing bids never consume budget) |
| `src/metrics.h` / `src/metrics.cpp` | Observability — latency histogram, p50/p95/p99, bid and no-bid-reason counters, a p99 alert budget (the on-call signal), JSON snapshot |
| `src/matching.h` / `src/matching.cpp` | Rider-driver matching — pure eligibility check, weighted ETA/rating/load/fairness score, pluggable ML model scorer, deterministic A/B experiment variants |
| `src/main.cpp` | Demo driver — 100 campaigns, 100,000 seeded auctions, paced 50,000 auctions/second feed across 4 workers |

## Matching Platform update (Dec 9, 2026)

Built as the role project update for **Uber — Software Engineer II,
Matching Platform (Job 304215)**: the JD asks for a low-latency platform
making millions of real-time match decisions per second, modular systems
that let new products ship without rework, and an ML platform for
matching (real-time inference, model deployment, experimentation).

- **Eligibility is a pure function** (`Eligible`): online, enough seats,
  under the 3-active-trip cap, ETA within the rider's max wait, and no
  more than 2 zones away. The rule set changes without touching scoring
  or the engine — the modular-architecture point.
- **Weighted scoring** (`ScoreMatch`): ETA, driver rating, current load,
  and an idle-time fairness term that spreads work to drivers waiting
  longest (marketplace health), plus the model score.
- **The ML platform is an interface** (`ModelScorer`): a deployed model
  implements `Score()` and swaps in without rewriting the engine — model
  deployment without rework. A seeded deterministic stub stands in for
  the model so runs are reproducible with no model server.
- **Experimentation is built in**: control weights keep fairness as a
  small tie-breaker; challenger weights triple it. Requests are bucketed
  deterministically by request id, so a scoring change ships as an A/B
  test, not a global flip.
- **Measured behaviour (this machine):** 10,000 seeded match decisions
  over 50 drivers take about 0.4–1.1 µs per decision (runs vary with
  machine load); all 10,000 matched. The decision path is pure
  arithmetic over the candidate list — no I/O, no locks — so it fits
  inside the same lock-free, histogram-measured hot path as the auction
  engine.

## How to run

```bash
make test   # 323 tests, all passing (100 bid engine + 223 matching)
make demo   # run the 100,000-auction demo, print throughput + latency
```

## Measured behaviour (demo run, this machine)

```
service benchmark: 100000 bids from 100000 auctions x 100 campaigns in 0.468526s (4.68526us per auction, single thread)
auctions: 100000
bids: 100000 (100%)
no-bid targeting: 0
no-bid budget: 0
no-bid floor: 0
total bid value (cents): 32774115
elapsed (s): 2.00067
throughput (auctions/s): 49983
latency p50 (us): 739
latency p95 (us): 8550
latency p99 (us): 13720
p99 alert (budget 1000us): YES
```

The same numbers are in `metrics.json`, written by the demo run. The
service benchmark is the stable number: evaluating one auction against
100 campaigns costs ~3–5 µs on one thread. End-to-end latency on this
shared machine is dominated by thread scheduling (load average ~19
while this ran, from other work on the same host), which is why p99
trips the 1,000 µs alert budget — the alert firing is the observability
stack doing its job, not a claim that p99 is 1 ms.

## Performance notes

- Targeting is a bitmask test (one AND), not a set lookup: the first
  version used `std::set` and measured ~10 µs of service time per
  auction across 200 campaigns; the bitmask cut that to ~5 µs across
  100 campaigns.
- Idle workers sleep 20 µs instead of spin-yielding: on a small machine
  spinning workers starve the intake thread and inflate queueing
  latency.
- The paced feed matters: pushing all 100,000 auctions at once floods
  the queues and measures burst queueing (p50 29 ms), not service
  latency. The demo paces intake at 50,000 auctions/second so latency
  reflects the evaluate path plus scheduling.

## Honest limits

- No real auction traffic, advertisers, or exchange protocol: auctions
  and campaigns are seeded synthetic data, and the "win" is placing a
  bid, not winning a real auction.
- The latency numbers are from one local run on this machine, not a
  production SLO.
- No Rust or Go: the JD lists C++, Java, Rust, and Go; this project is
  C++17 with the standard library only, which the JD accepts.
- No distributed deployment: the engine is one process with worker
  threads. Scaling to multiple hosts, service discovery, and a real
  metrics backend are named extensions, not claims.
