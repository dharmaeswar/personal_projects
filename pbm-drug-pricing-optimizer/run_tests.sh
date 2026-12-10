#!/usr/bin/env bash
# Run the full pytest suite for the PBM drug pricing optimizer.
set -euo pipefail
cd "$(dirname "$0")"
PY="${PYTEST_VENV:-$HOME/workspace/goals/sponsored-job-search/hidden_files/venv-pytest/bin/python}"
"$PY" -m pytest -q tests
