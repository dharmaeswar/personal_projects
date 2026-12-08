"""MLflow-style experiment tracking and model registry, local stand-in.

Production equivalent: MLflow tracking (log_param / log_metric /
log_model) and the MLflow Model Registry (register, stage transitions).
The local stand-in keeps the same contract in memory: runs are numbered,
metrics are comparable across runs, and a model version can only move to
Production with a recorded reason.
"""

import datetime


class Experiment:
    def __init__(self, name):
        self.name = name
        self.runs = []
        self.registry = {}  # model_name -> list of versions

    def log_run(self, params, metrics, tags=None):
        run = {
            "run_id": f"run-{len(self.runs) + 1:03d}",
            "params": dict(params),
            "metrics": dict(metrics),
            "tags": dict(tags or {}),
            "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
        self.runs.append(run)
        return run

    def best_run(self, metric, higher_is_better=True):
        scored = [r for r in self.runs if metric in r["metrics"]]
        if not scored:
            return None
        return (max if higher_is_better else min)(
            scored, key=lambda r: r["metrics"][metric])

    def register_model(self, model_name, run_id, description=""):
        versions = self.registry.setdefault(model_name, [])
        version = {
            "version": len(versions) + 1,
            "run_id": run_id,
            "stage": "None",
            "description": description,
            "history": [],
        }
        versions.append(version)
        return version

    def transition_stage(self, model_name, version_number, stage, reason):
        for v in self.registry.get(model_name, []):
            if v["version"] == version_number:
                if stage == "Production" and not reason:
                    raise ValueError("Production transition needs a reason")
                v["history"].append({"from": v["stage"], "to": stage,
                                     "reason": reason})
                v["stage"] = stage
                return v
        raise ValueError(f"model {model_name} v{version_number} not found")
