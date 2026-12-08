"""MLflow-style experiment tracking, stored as a local JSON run log.

Each run records its parameters, metrics, dataset fingerprint and
model name. ``best_run`` picks the winner on a chosen metric. This is
a local stand-in for an MLflow tracking server: same shape of record,
no server required.
"""

from __future__ import annotations

import json
import time
from pathlib import Path


class RunLog:
    """Append-only JSON run log (one JSON object per line)."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def log_run(self, model_name: str, params: dict, metrics: dict, dataset_fingerprint: str) -> dict:
        run = {
            "run_id": f"run-{int(time.time() * 1000)}",
            "model": model_name,
            "params": params,
            "metrics": metrics,
            "dataset_fingerprint": dataset_fingerprint,
            "logged_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(run) + "\n")
        return run

    def read_runs(self) -> list[dict]:
        if not self.path.exists():
            return []
        runs = []
        with self.path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if line:
                    runs.append(json.loads(line))
        return runs

    def best_run(self, metric: str, higher_is_better: bool = False) -> dict | None:
        runs = [r for r in self.read_runs() if metric in r.get("metrics", {})]
        if not runs:
            return None
        return (max if higher_is_better else min)(runs, key=lambda r: r["metrics"][metric])
