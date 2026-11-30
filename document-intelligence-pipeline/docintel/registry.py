"""Versioned pipeline registry: the ML lifecycle layer.

Every pipeline run is recorded under a version with its config, its
evaluation metrics and its stage (staging -> production -> archived).
Only one version is production at a time; promotion is explicit, and a
rollback restores the previous production version. This is the same
shape as the versioning / experimentation / maintenance half of the
production ML pipeline the JD asks for.
"""

from __future__ import annotations

import json


class PipelineVersion:
    def __init__(self, version, config, metrics, stage="staging"):
        self.version = version
        self.config = config
        self.metrics = metrics
        self.stage = stage

    def to_dict(self):
        return {"version": self.version, "config": self.config,
                "metrics": self.metrics, "stage": self.stage}


class Registry:
    def __init__(self):
        self.versions = {}  # version -> PipelineVersion

    def register(self, version, config, metrics):
        if version in self.versions:
            raise ValueError(f"version {version} already registered")
        self.versions[version] = PipelineVersion(version, config, metrics)
        return self.versions[version]

    def promote(self, version):
        if version not in self.versions:
            raise ValueError(f"unknown version {version}")
        for v in self.versions.values():
            if v.stage == "production":
                v.stage = "archived"
        self.versions[version].stage = "production"
        return self.versions[version]

    def rollback(self):
        """Restore the most recent archived version to production."""
        archived = [v for v in self.versions.values()
                    if v.stage == "archived"]
        if not archived:
            raise ValueError("nothing to roll back to")
        target = sorted(archived, key=lambda v: v.version)[-1]
        for v in self.versions.values():
            if v.stage == "production":
                v.stage = "archived"
        target.stage = "production"
        return target

    def production(self):
        for v in self.versions.values():
            if v.stage == "production":
                return v
        return None

    def to_json(self):
        return json.dumps([v.to_dict() for v in self.versions.values()],
                          indent=2)
