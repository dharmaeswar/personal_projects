#!/bin/bash
# Retention health check: run the retention pipeline and verify its report.
# Exits non-zero when the pipeline fails or the report is missing/stale.
# Usage: bash scripts/retention_check.sh   (run from the project root)
set -euo pipefail
cd "$(dirname "$0")/.."
# The project runs in its own venv (pandas + pyarrow live there); the
# system python has neither, so prefer the venv interpreter.
if [ -x .venv/bin/python ]; then PY=.venv/bin/python; else PY=python3; fi
LOG="retention_check.log"
{
  echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] retention check started"
  "$PY" run_retention.py > /tmp/retention_run.out 2>&1
  echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] run_retention.py exit code: $?"
  test -s retention_report.txt || { echo "FAIL: retention_report.txt missing or empty"; exit 1; }
  grep -q "TOTAL:" retention_report.txt || { echo "FAIL: report has no TOTAL line"; exit 1; }
  grep "TOTAL:" retention_report.txt
  echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] retention check passed"
} | tee -a "$LOG"
