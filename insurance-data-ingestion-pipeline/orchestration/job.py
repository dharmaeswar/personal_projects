"""Glue-style orchestration: ordered job steps with retries and a run
manifest. No AWS APIs are called; this is a local simulation of the
orchestration concepts.
"""

import json
import time


def run_step(name, fn, max_retries=2):
    """Run one job step with retries. Returns (ok, attempts, error)."""
    attempts = 0
    while attempts <= max_retries:
        attempts += 1
        try:
            result = fn()
            return True, attempts, result
        except Exception as exc:  # noqa: BLE001 - retry then surface
            error = str(exc)
            if attempts > max_retries:
                return False, attempts, error
            time.sleep(0.1)
    return False, attempts, "unreachable"


def build_manifest(run_id, steps):
    """Run manifest: step name -> (ok, attempts). Written as JSON."""
    return json.dumps(
        {"run_id": run_id, "steps": {name: {"ok": ok, "attempts": n} for name, (ok, n, _) in steps.items()}},
        indent=2,
    )
