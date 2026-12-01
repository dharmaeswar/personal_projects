"""Versioned model registry with a promotion gate.

Models move staging -> production -> archived. Only one version is
production at a time, and promotion requires the candidate to beat the
current production version on a chosen metric (plus metric floors), so a
regressing model can never be promoted by accident.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field

STAGES = ("staging", "production", "archived")


@dataclass
class ModelVersion:
    version: str
    metrics: dict
    artifacts: dict
    stage: str = "staging"
    dataset_fingerprint: str = ""
    code_version: str = ""


class ModelRegistry:
    def __init__(self, store_path: str):
        self.store_path = store_path
        self.versions: dict[str, ModelVersion] = {}
        if os.path.exists(store_path):
            with open(store_path, encoding="utf-8") as fh:
                for name, data in json.load(fh).items():
                    self.versions[name] = ModelVersion(**data)

    def _save(self) -> None:
        with open(self.store_path, "w", encoding="utf-8") as fh:
            json.dump({k: asdict(v) for k, v in self.versions.items()},
                      fh, indent=2, sort_keys=True)

    def register(self, version: str, metrics: dict, artifacts: dict,
                 dataset_fingerprint: str = "", code_version: str = "") -> ModelVersion:
        if version in self.versions:
            raise ValueError(f"version {version!r} already registered")
        mv = ModelVersion(version, metrics, artifacts, "staging",
                          dataset_fingerprint, code_version)
        self.versions[version] = mv
        self._save()
        return mv

    def production(self) -> ModelVersion | None:
        for mv in self.versions.values():
            if mv.stage == "production":
                return mv
        return None

    def promote(self, version: str, metric: str, min_improvement: float = 0.0,
                floors: dict | None = None) -> dict:
        """Promote a staged version to production if it clears the gate.

        Returns a verdict dict naming the exact check that failed, if any.
        """
        mv = self.versions.get(version)
        if mv is None:
            return {"promoted": False, "reason": f"unknown version {version!r}"}
        if mv.stage != "staging":
            return {"promoted": False,
                    "reason": f"version {version!r} is {mv.stage}, not staging"}
        for name, floor in (floors or {}).items():
            value = mv.metrics.get(name)
            if value is None or value < floor:
                return {"promoted": False,
                        "reason": f"metric floor failed: {name}={value} < {floor}"}
        current = self.production()
        if current is not None:
            if current.dataset_fingerprint and mv.dataset_fingerprint \
                    and current.dataset_fingerprint != mv.dataset_fingerprint:
                return {"promoted": False,
                        "reason": "candidate trained on a different dataset than production"}
            delta = mv.metrics.get(metric, 0) - current.metrics.get(metric, 0)
            if delta < min_improvement:
                return {"promoted": False,
                        "reason": f"{metric} delta {delta:.4f} < required {min_improvement}"}
        if current is not None:
            current.stage = "archived"
        mv.stage = "production"
        self._save()
        return {"promoted": True, "version": version,
                "previous_production": current.version if current else None}

    def rollback(self) -> ModelVersion | None:
        """Restore the most recently archived version to production."""
        archived = [mv for mv in self.versions.values() if mv.stage == "archived"]
        if not archived:
            return None
        current = self.production()
        if current is not None:
            current.stage = "archived"
        target = archived[-1]
        target.stage = "production"
        self._save()
        return target
