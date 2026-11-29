"""Pipeline orchestration: config-driven runs with retries.

A pipeline config is the unit a platform team ships: source, transform
steps, quality checks, sink zone/dataset. ``Pipeline.run`` executes it
end to end — ingest, transform, quality gate, lake write, event publish
— the way a Step Functions state machine would, including a retry
policy for transient failures. Runs are recorded with row counts and
status so failures are diagnosable, not silent.
"""
from __future__ import annotations

import time
import uuid
from typing import Any, Callable, Dict, List, Optional

from . import transforms
from .connectors import ConnectorRegistry
from .events import EventBus
from .lake import DataLake
from .quality import run_checks


class PipelineError(Exception):
    """Raised when a pipeline run fails after retries."""


class Pipeline:
    def __init__(self, config: Dict[str, Any], lake: DataLake,
                 connectors: ConnectorRegistry, bus: Optional[EventBus] = None):
        self.config = config
        self.name = config.get("name", "unnamed-pipeline")
        self.lake = lake
        self.connectors = connectors
        self.bus = bus
        self.max_retries = int(config.get("max_retries", 2))
        self.runs: List[Dict[str, Any]] = []

    def run(self, partition: Optional[str] = None) -> Dict[str, Any]:
        run_id = f"{self.name}-{uuid.uuid4().hex[:8]}"
        started = time.time()
        attempt = 0
        while True:
            attempt += 1
            try:
                result = self._execute(run_id, partition)
                result["attempts"] = attempt
                result["duration_seconds"] = round(time.time() - started, 3)
                self.runs.append(result)
                if self.bus:
                    self.bus.publish("pipeline.run.completed", result)
                return result
            except Exception as exc:  # noqa: BLE001 - retry then report
                if attempt > self.max_retries:
                    result = {
                        "run_id": run_id,
                        "pipeline": self.name,
                        "status": "failed",
                        "attempts": attempt,
                        "error": f"{type(exc).__name__}: {exc}",
                        "duration_seconds": round(time.time() - started, 3),
                    }
                    self.runs.append(result)
                    if self.bus:
                        self.bus.publish("pipeline.run.failed", result)
                    raise PipelineError(result["error"]) from exc
                time.sleep(0.05 * attempt)

    def _execute(self, run_id: str, partition: Optional[str]) -> Dict[str, Any]:
        source_name = self.config["source"]
        connector = self.connectors.get(source_name)
        raw = list(connector.read())
        # Bronze: raw landing, exactly as ingested.
        self.lake.write("bronze", self.config["sink"]["dataset"], raw,
                        partition=partition, run_id=run_id)
        transformed = transforms.apply_transforms(
            raw, self.config.get("transforms", []))
        good, quarantined, dq_report = run_checks(
            transformed, self.config.get("quality", []))
        sink = self.config["sink"]
        entry = self.lake.write(sink.get("zone", "silver"), sink["dataset"],
                                good, partition=partition, run_id=run_id)
        if quarantined:
            self.lake.write("bronze", f"{sink['dataset']}_quarantine",
                            quarantined, partition=partition, run_id=run_id)
        return {
            "run_id": run_id,
            "pipeline": self.name,
            "status": "succeeded",
            "rows_ingested": len(raw),
            "rows_transformed": len(transformed),
            "rows_written": len(good),
            "rows_quarantined": len(quarantined),
            "quality": dq_report,
            "lake_version": entry["version"],
        }


def load_pipeline(config: Dict[str, Any], lake: DataLake,
                  connectors: ConnectorRegistry,
                  bus: Optional[EventBus] = None) -> Pipeline:
    """Validate the minimum config keys, then build the pipeline."""
    for key in ("source", "sink"):
        if key not in config:
            raise PipelineError(f"pipeline config missing {key!r}")
    if "dataset" not in config["sink"]:
        raise PipelineError("pipeline config sink missing 'dataset'")
    return Pipeline(config, lake, connectors, bus)
