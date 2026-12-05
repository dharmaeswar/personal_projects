"""End-to-end demo: generate ticks, store as Parquet, replay, backtest."""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from replay.algo_selection import (
    compare_algos,
    crowd_percentile,
    seeded_peer_costs,
)
from replay.backtest import backtest_ticks
from replay.execution import execution_summary
from replay.ingest import generate_ticks, read_ticks_csv, write_ticks_csv
from replay.replay import ReplayEngine, to_bars
from replay.scheduler import Cluster, Scheduler
from replay.store import compression_ratio, read_parquet, write_parquet


def main() -> None:
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "demo_out")
    os.makedirs(out, exist_ok=True)

    ticks_a = generate_ticks("ES", 1_700_000_000_000_000_000, 5_000, seed=7)
    ticks_b = generate_ticks("NQ", 1_700_000_000_000_000_000, 5_000, seed=8)
    csv_path = os.path.join(out, "ticks.csv")
    write_ticks_csv(csv_path, ticks_a + ticks_b)
    print(f"wrote {len(ticks_a) + len(ticks_b)} ticks to {csv_path}")

    pq_path = os.path.join(out, "ticks.parquet")
    stats = write_parquet(pq_path, ticks_a + ticks_b)
    ratio = compression_ratio(os.path.getsize(csv_path), stats["bytes"])
    print(f"parquet: {stats['rows']} rows, {stats['bytes']} bytes, "
          f"{ratio:.2f}x smaller than CSV")

    loaded = read_parquet(pq_path, symbol="ES")
    print(f"read back {len(loaded)} ES ticks from Parquet")

    seen: list = []
    engine = ReplayEngine([ticks_a, ticks_b])
    run_stats = engine.run([lambda t, i: seen.append(t)])
    print(f"replayed {run_stats['events']} events in order, "
          f"max gap {run_stats['max_gap_ns']} ns")

    bars = to_bars(read_ticks_csv(csv_path), bar_ns=1_000_000)
    print(f"built {len(bars)} one-millisecond bars from trade ticks")
    result = backtest_ticks(read_ticks_csv(csv_path), 1_000_000, lookback=5)
    print(f"backtest: {result['trades']} trades, total return "
          f"{result['total_return']:.4f}, Sharpe {result['sharpe']:.2f}, "
          f"max drawdown {result['max_drawdown']:.4f}")

    # Agency execution: buy 10,000 shares across the ES bars.
    es_bars = to_bars([t for t in ticks_a if t.side == "T"], bar_ns=1_000_000)
    exec_result = execution_summary(
        es_bars, 10_000, "buy", avg_daily_volume=1_000_000,
        volatility_bps=120.0, schedule="twap",
    )
    print(f"execution (TWAP buy 10,000): filled "
          f"{exec_result['filled_qty']}/{exec_result['total_qty']} at "
          f"avg {exec_result['avg_fill_price']:.2f}, shortfall "
          f"{exec_result['implementation_shortfall_bps']:.1f} bps, VWAP "
          f"slippage {exec_result['vwap_slippage_bps']:.1f} bps, "
          f"estimated impact {exec_result['estimated_impact_bps']:.1f} bps")

    # Broker-algo selection: same 10,000-share buy, four algos ranked
    # by total expected cost, then benchmarked against a seeded crowd.
    comparison = compare_algos(
        es_bars, 10_000, "buy", avg_daily_volume=1_000_000,
        volatility_bps=120.0,
    )
    ranked = {r["algo"]: r for r in comparison["results"]}
    rank_line = ", ".join(
        f"{a} {ranked[a]['total_expected_cost_bps']:.1f} bps"
        for a in comparison["ranking"])
    print(f"algo comparison (buy 10,000): ranked {rank_line}; "
          f"recommended {comparison['recommended_algo']}")
    peers = seeded_peer_costs(200, seed=7, mean_bps=140.0, sd_bps=15.0)
    best_cost = ranked[comparison["recommended_algo"]][
        "total_expected_cost_bps"]
    print(f"crowd benchmark: recommended algo cost {best_cost:.1f} bps "
          f"beats {crowd_percentile(best_cost, peers):.0f}% of 200 "
          f"seeded peer executions")

    sched = Scheduler(Cluster(total_cpus=8, total_mem_gb=32))
    job = sched.submit("nightly-replay", cpus=4, mem_gb=16,
                       command="python run_replay.py")
    started = sched.schedule()
    print(f"scheduler started {len(started)} job(s): {[j.name for j in started]}")
    sched.finish(job, success=True)
    print(f"scheduler status: {sched.status()}")


if __name__ == "__main__":
    main()
