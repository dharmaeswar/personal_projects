#!/usr/bin/env bash
# Runs the full test suite for the Prepayment Model Serving API.
# Pure standard library plus pytest; no Java, no web framework needed.
set -euo pipefail
cd "$(dirname "$0")"
python3 -m pytest -q
