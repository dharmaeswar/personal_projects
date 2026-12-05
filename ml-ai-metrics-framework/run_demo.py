"""Demo: one end-to-end pass through the framework with no arguments.

Builds the C++ core (via the shell script if the library is missing),
collects two synthetic inference releases, stores them, analyses the
current release, checks it against the baseline, and writes an SVG
chart. All data is synthetic and seeded; nothing here measures a real
service.
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

from mlmetrics import Metrics, MetricStore  # noqa: E402
from mlmetrics.analysis import describe  # noqa: E402
from mlmetrics.monitor import Monitor  # noqa: E402
from mlmetrics.plot import line_chart_svg  # noqa: E402

LIB = os.path.join(ROOT, "mlmetrics", "libmetrics.so")
if not os.path.exists(LIB):
    subprocess.run(["bash", os.path.join(ROOT, "scripts", "build_cpp.sh")],
                   check=True)

OUT = os.path.join(ROOT, "demo_out")
os.makedirs(OUT, exist_ok=True)

import random  # noqa: E402

store = MetricStore(os.path.join(OUT, "metrics.db"))
for release, seed, mean in (("v1.1", 7, 82.0), ("v1.2", 8, 86.0)):
    rng = random.Random(seed)
    rows = []
    metrics = Metrics()  # fresh registry per release, so snapshots are per-release
    for i in range(500):
        latency = max(rng.gauss(mean, 14.0) + (18.0 if i % 97 == 0 else 0.0), 1.0)
        metrics.histogram_observe("inference_latency_ms", latency)
        metrics.counter_inc("requests_total", 1.0)
        rows.append(("inference_latency_ms", 1_700_000_000 + i * 5, latency,
                     release, "inference-service", "host-1"))
    store.insert_many(rows)
    snap = metrics.snapshot()
    metrics.close()
    hist = snap["histograms"]["inference_latency_ms"]
    print(f"{release}: C++ p50={hist['p50']:.1f}ms p95={hist['p95']:.1f}ms "
          f"count={hist['count']}")

for release in ("v1.1", "v1.2"):
    series = store.series("inference_latency_ms", release=release)
    stats = describe(series)
    print(f"{release}: stored n={stats['count']} mean={stats['mean']:.1f}ms "
          f"p95={stats['p95']:.1f}ms")

result = Monitor.check_regression(
    store.series("inference_latency_ms", release="v1.1"),
    store.series("inference_latency_ms", release="v1.2"))
print(f"v1.2 vs v1.1 baseline: {result['verdict']} "
      f"(mean change {result['mean_change_pct']:.1f}%)")

svg = line_chart_svg(store.series("inference_latency_ms", release="v1.2"),
                     "inference_latency_ms v1.2", threshold=120)
with open(os.path.join(OUT, "latency_v1.2.svg"), "w") as fh:
    fh.write(svg)
print(f"chart written to {os.path.join(OUT, 'latency_v1.2.svg')}")
store.close()
