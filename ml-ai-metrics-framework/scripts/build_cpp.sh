#!/usr/bin/env bash
# Build the C++ metrics core into libmetrics.so (next to this script's parent).
# Usage: bash scripts/build_cpp.sh
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
g++ -O2 -std=c++17 -shared -fPIC -I"$ROOT/cpp" \
    "$ROOT/cpp/metrics.cpp" -o "$ROOT/mlmetrics/libmetrics.so"
echo "built $ROOT/mlmetrics/libmetrics.so"
