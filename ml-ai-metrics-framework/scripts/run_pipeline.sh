#!/usr/bin/env bash
# End-to-end pipeline: build the C++ core, collect two synthetic releases,
# analyse the current release, compare it with the baseline, and write a
# chart. Exit code 1 when the monitor reports a regression.
# Usage: bash scripts/run_pipeline.sh [work-dir]
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK="${1:-$ROOT/demo_out}"
mkdir -p "$WORK"
cd "$ROOT"

bash scripts/build_cpp.sh
python3 -m mlmetrics.cli collect --db "$WORK/metrics.db" --release v1.1 --n 500 --seed 7
python3 -m mlmetrics.cli collect --db "$WORK/metrics.db" --release v1.2 --n 500 --seed 8
python3 -m mlmetrics.cli analyse --db "$WORK/metrics.db" \
    --metric inference_latency_ms --release v1.2 \
    --chart "$WORK/latency_v1.2.svg" --threshold 120
python3 -m mlmetrics.cli monitor --db "$WORK/metrics.db" \
    --metric inference_latency_ms --baseline v1.1 --current v1.2
echo "pipeline done; outputs in $WORK"
