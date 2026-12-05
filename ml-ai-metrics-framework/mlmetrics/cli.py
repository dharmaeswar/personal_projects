"""CLI: collect, analyse and monitor ML/AI software performance metrics.

Usage:
    python -m mlmetrics.cli collect --db metrics.db --release v1.2 --n 500
    python -m mlmetrics.cli analyse --db metrics.db --metric inference_latency_ms
    python -m mlmetrics.cli monitor --db metrics.db --metric inference_latency_ms \\
        --baseline v1.1 --current v1.2 --warn 120 --critical 200
"""
import argparse
import json
import sys

from .analysis import compare_windows, describe
from .bindings import Metrics
from .monitor import Monitor, Threshold
from .plot import line_chart_svg
from .store import MetricStore


def _collect(args):
    import random
    rng = random.Random(args.seed)
    store = MetricStore(args.db)
    metrics = Metrics()
    rows = []
    base = args.start_ts
    for i in range(args.n):
        # Simulated inference request: latency in ms, throughput counter.
        latency = rng.gauss(82.0, 14.0) + (18.0 if i % 97 == 0 else 0.0)
        handle = metrics.timer_start()
        metrics.histogram_observe("inference_latency_ms", max(latency, 1.0))
        metrics.timer_stop(handle, "request_wall_ms")
        metrics.counter_inc("requests_total", 1.0)
        metrics.gauge_set("gpu_util_pct", 40.0 + rng.gauss(0.0, 8.0))
        rows.append(("inference_latency_ms", base + i * 5, max(latency, 1.0),
                     args.release, "inference-service", "host-1"))
    store.insert_many(rows)
    snap = metrics.snapshot()
    metrics.close()
    store.close()
    print(f"collected {args.n} samples for release {args.release} into {args.db}")
    print("C++ snapshot p95 latency (ms): "
          f"{snap['histograms']['inference_latency_ms']['p95']:.2f}")
    return 0


def _analyse(args):
    store = MetricStore(args.db)
    series = store.series(args.metric, release=args.release)
    stats = describe(series)
    print(json.dumps({"metric": args.metric, "release": args.release,
                      **stats}, indent=2))
    if args.chart:
        svg = line_chart_svg(series, f"{args.metric} ({args.release or 'all'})",
                             threshold=args.threshold)
        with open(args.chart, "w") as fh:
            fh.write(svg)
        print(f"chart written to {args.chart}")
    store.close()
    return 0


def _monitor(args):
    store = MetricStore(args.db)
    base = store.series(args.metric, release=args.baseline)
    cur = store.series(args.metric, release=args.current)
    result = Monitor.check_regression(base, cur, tolerance_pct=args.tolerance)
    print(json.dumps(result, indent=2, default=str))
    store.close()
    return 0 if result["verdict"] in ("no significant change", "improvement") else 1


def main(argv=None):
    parser = argparse.ArgumentParser(prog="mlmetrics")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("collect", help="collect synthetic inference metrics")
    p.add_argument("--db", default="metrics.db")
    p.add_argument("--release", default="v1.2")
    p.add_argument("--n", type=int, default=500)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--start-ts", type=float, default=1_700_000_000)
    p.set_defaults(fn=_collect)

    p = sub.add_parser("analyse", help="summarise one metric from the store")
    p.add_argument("--db", default="metrics.db")
    p.add_argument("--metric", default="inference_latency_ms")
    p.add_argument("--release", default=None)
    p.add_argument("--chart", default=None)
    p.add_argument("--threshold", type=float, default=None)
    p.set_defaults(fn=_analyse)

    p = sub.add_parser("monitor", help="compare a release against a baseline")
    p.add_argument("--db", default="metrics.db")
    p.add_argument("--metric", default="inference_latency_ms")
    p.add_argument("--baseline", required=True)
    p.add_argument("--current", required=True)
    p.add_argument("--tolerance", type=float, default=10.0)
    p.set_defaults(fn=_monitor)

    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
