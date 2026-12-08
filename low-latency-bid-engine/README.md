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
| `src/main.cpp` | Demo driver — 200 campaigns, 100,000 seeded auctions, paced 200,000 auctions/second feed across 4 workers |

## How to run

```bash
make test   # 100 tests, all passing
make demo   # run the 100,000-auction demo, print throughput + latency
```

## Measured behaviour (demo run, this machine)

```
auctions: 100000
bids: 99999 (99.999%)
no-bid targeting: 0
no-bid budget: 1
no-bid floor: 0
total bid value (cents): 34686024
elapsed (s): 0.500475
throughput (auctions/s): 199810
latency p50 (us): 42
latency p95 (us): 156
latency p99 (us): 795
p99 alert (budget 1000us): no
```

The same numbers are in `metrics.json`, written by the demo run.

## Performance notes

- Targeting is a bitmask test (one AND), not a set lookup: the first
  version used `std::set` and measured ~16 µs of service time per
  auction across 200 campaigns; the bitmask cut that to ~3 µs and took
  p50 latency from 5.8 ms to 42 µs at a 200,000 auctions/second feed.
- Idle workers sleep 20 µs instead of spin-yielding: on a small machine
  spinning workers starve the intake thread and inflate queueing
  latency.
- The paced feed matters: pushing all 100,000 auctions at once floods
  the queues and measures burst queueing (p50 29 ms), not service
  latency. The demo paces intake at 200,000 auctions/second so latency
  reflects the evaluate path.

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
