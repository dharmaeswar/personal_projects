"""CI/CD pipeline for ML models, modelled in code.

A pipeline is an ordered list of stages (test, build, scan, deploy), each
with named checks. A stage runs only if every earlier stage passed; a failed
gate names the exact check, stops the pipeline, and the deploy stage can
roll back to the previous version. The same stage list is mirrored in the
real GitHub Actions workflow at .github/workflows/mlops-ci.yml, and
``validate_workflow`` checks that file carries the required jobs.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class StageResult:
    name: str
    passed: bool
    detail: str
    checks: dict = field(default_factory=dict)


@dataclass
class Stage:
    name: str
    checks: dict  # check name -> callable returning (bool, detail)

    def run(self) -> StageResult:
        results = {}
        for name, check in self.checks.items():
            ok, detail = check()
            results[name] = {"passed": ok, "detail": detail}
            if not ok:
                return StageResult(self.name, False,
                                   f"check failed: {name} — {detail}", results)
        return StageResult(self.name, True, "all checks passed", results)


class MLPipeline:
    """Ordered CI/CD stages with stop-on-failure and rollback."""

    def __init__(self, stages: list[Stage], deploy_version: str,
                 previous_version: str | None = None):
        self.stages = stages
        self.deploy_version = deploy_version
        self.previous_version = previous_version
        self.deployed_version: str | None = None
        self.results: list[StageResult] = []

    def run(self) -> dict:
        self.results = []
        for stage in self.stages:
            result = stage.run()
            self.results.append(result)
            if not result.passed:
                return {"deployed": False, "stopped_at": stage.name,
                        "reason": result.detail,
                        "stages": [r.name for r in self.results]}
        self.deployed_version = self.deploy_version
        return {"deployed": True, "version": self.deploy_version,
                "stages": [r.name for r in self.results]}

    def rollback(self) -> str | None:
        self.deployed_version = self.previous_version
        return self.deployed_version


REQUIRED_WORKFLOW_JOBS = ("test", "build", "scan", "deploy")


def validate_workflow(workflow_text: str) -> dict:
    """Check a GitHub Actions workflow carries the required ML CI/CD jobs."""
    missing = [job for job in REQUIRED_WORKFLOW_JOBS
               if f"{job}:" not in workflow_text]
    problems = []
    if missing:
        problems.append(f"missing jobs: {', '.join(missing)}")
    if "pytest" not in workflow_text:
        problems.append("no pytest step in the test job")
    if "docker" not in workflow_text.lower():
        problems.append("no docker build step")
    if "rollback" not in workflow_text.lower():
        problems.append("no rollback step on deploy failure")
    return {"valid": not problems, "problems": problems}
